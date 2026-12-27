from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from orgs.models import Unit
from . import services
from datetime import date

from django.contrib.auth import get_user_model
from django.utils import timezone

from core.permissions import IsOrgAdmin
from notifications.services import send_to_user
from orgs.services import active_assignments, holders, user_roles
from . import reports
from .models import Announcement, LoopDelivery, LoopRule, Request


class EventSerializer(serializers.Serializer):
    action = serializers.CharField()
    from_level = serializers.CharField()
    to_level = serializers.CharField()
    note = serializers.CharField()
    created_at = serializers.DateTimeField()
    actor = serializers.SerializerMethodField()

    def get_actor(self, e):
        return (e.actor.full_name or e.actor.email) if e.actor else "System"


class RequestSerializer(serializers.ModelSerializer):
    origin_name = serializers.CharField(source="origin_unit.name", read_only=True)
    level_label = serializers.CharField(source="get_level_display", read_only=True)
    can_act = serializers.SerializerMethodField()
    events = EventSerializer(many=True, read_only=True)

    class Meta:
        model = Request
        fields = ["id", "kind", "theme", "title", "note", "file_url", "event_date", "extra", "origin_unit",
                  "origin_name", "level", "level_label", "status", "needs_churchboard", "reference",
                  "approved_by_name", "approved_by_title", "closed_at", "created_at", "can_act",
                  "level_started_at", "due_at", "events"]
        read_only_fields = ["level", "status", "reference", "closed_at", "created_at"]

    def get_can_act(self, r):
        return services.can_act(self.context["request"].user, r)

    def to_representation(self, r):
        data = super().to_representation(r)
        # Senders see where a letter is, never the clock. Only approvers see timers.
        if not self.context["show_timers"]:
            data.pop("due_at", None)
            data.pop("level_started_at", None)
        return data


class RequestViewSet(viewsets.ModelViewSet):
    serializer_class = RequestSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return services.visible_requests(self.request.user).select_related("origin_unit").prefetch_related("events__actor")

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["show_timers"] = services.sees_timers(self.request.user)
        return ctx

    def create(self, request):
        d = request.data
        unit = get_object_or_404(Unit, pk=d.get("origin_unit"), organisation=request.user.organisation)
        kind = d.get("kind", "letter")
        common = dict(user=request.user, title=d.get("title", ""), event_date=d.get("event_date") or None,
                      extra=d.get("extra") or {})
        try:
            if kind == "poster_request":
                req = services.submit_poster_request(origin_unit=unit, note=d.get("note", ""),
                                                     acknowledge_late=bool(d.get("acknowledge_late")), **common)
            elif kind == "poster_upload":
                req = services.submit_poster_upload(media_unit=unit, file_url=d.get("file_url", ""), **common)
            else:
                req = services.submit_request(origin_unit=unit, kind=kind, theme=d.get("theme", "general"),
                                              note=d.get("note", ""), file_url=d.get("file_url", ""), **common)
        except services.WorkflowError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(self.get_serializer(req).data, status=201)

    @action(detail=True, methods=["post"])
    def act(self, request, pk=None):
        self.get_object()  # enforces visibility
        try:
            req = services.act(pk, request.user, request.data.get("action", ""), request.data.get("note", ""), request.data.get("file_url", ""))
        except services.WorkflowError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(self.get_serializer(req).data)

    @action(detail=True, methods=["post"])
    def resubmit(self, request, pk=None):
        self.get_object()
        try:
            req = services.resubmit(pk, request.user, request.data.get("note", ""))
        except services.WorkflowError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(self.get_serializer(req).data)


    @action(detail=True, methods=["get"])
    def stamped(self, request, pk=None):
        """The approved letter as a PDF with the APPROVED stamp and QR code."""
        req = self.get_object()
        if req.status != "approved":
            return Response({"detail": "Only approved requests have a stamp."}, status=400)
        from .stamp import stamped_pdf
        resp = HttpResponse(stamped_pdf(req), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{req.reference.replace("/", "-")}.pdf"'
        return resp


class VerifyLetterView(APIView):
    """Public: a host church checks the reference printed on the stamp."""
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "public"

    def get(self, request, reference):
        r = Request.objects.filter(reference=reference, status="approved").select_related("origin_unit").first()
        if not r:
            return Response({"valid": False}, status=404)
        return Response({"valid": True, "title": r.title, "from": r.origin_unit.name,
                         "approved_by": r.approved_by_name, "approved_by_title": r.approved_by_title,
                         "approved_at": r.closed_at})


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def cron_escalate(request):
    """Vercel Cron calls this every minute with 'Authorization: Bearer <CRON_SECRET>'."""
    secret = settings.CRON_SECRET
    if not secret or request.headers.get("Authorization") != f"Bearer {secret}":
        return HttpResponse(status=401)
    from core.models import Heartbeat
    n = services.escalate_overdue()
    Heartbeat.objects.update_or_create(name="escalation", defaults={"last_run": timezone.now(), "detail": f"{n} moved"})
    return JsonResponse({"escalated": n})


class LoopRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoopRule
        fields = ["id", "name", "on_event", "kind", "theme", "target_unit", "mode", "action_hours", "is_active"]


class LoopRuleViewSet(viewsets.ModelViewSet):
    serializer_class = LoopRuleSerializer
    permission_classes = [IsOrgAdmin]
    pagination_class = None

    def get_queryset(self):
        return LoopRule.objects.filter(organisation=self.request.user.organisation)

    def perform_create(self, s):
        s.save(organisation=self.request.user.organisation)


class DeliverySerializer(serializers.ModelSerializer):
    title = serializers.CharField(source="request.title")
    file_url = serializers.CharField(source="request.file_url")
    event_date = serializers.DateField(source="request.event_date")
    reference = serializers.CharField(source="request.reference")
    from_unit = serializers.CharField(source="request.origin_unit.name")

    class Meta:
        model = LoopDelivery
        fields = ["id", "request", "title", "file_url", "event_date", "reference", "from_unit", "mode", "due_at", "acknowledged_at"]


class DeliveryViewSet(viewsets.ReadOnlyModelViewSet):
    """What other departments have shared with my department (for example, approved posters)."""
    serializer_class = DeliverySerializer
    pagination_class = None

    def get_queryset(self):
        ids = active_assignments(self.request.user).values_list("position__unit_id", flat=True)
        return LoopDelivery.objects.filter(unit_id__in=list(ids)).select_related("request__origin_unit")

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        d = self.get_object()
        if not d.acknowledged_at:
            d.acknowledged_at, d.acknowledged_by = timezone.now(), request.user
            d.save(update_fields=["acknowledged_at", "acknowledged_by"])
        return Response(self.get_serializer(d).data)


class AnnouncementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Announcement
        fields = ["id", "title", "body", "unit", "starts_on", "ends_on", "created_at"]


class AnnouncementViewSet(viewsets.ModelViewSet):
    """Public to read (/api/announcements/?slug=mkusda). HODs, Council, Pastor and admin can post."""
    serializer_class = AnnouncementSerializer
    pagination_class = None
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_permissions(self):
        return [AllowAny()] if self.action == "list" else [IsOrgAdmin() if self.action == "destroy" else _Poster()]

    def get_queryset(self):
        from orgs.models import Organisation
        u = self.request.user
        org = u.organisation if u.is_authenticated and u.organisation_id else get_object_or_404(
            Organisation, slug=self.request.query_params.get("slug", ""))
        today = timezone.localdate()
        qs = Announcement.objects.filter(organisation=org)
        return qs if self.action != "list" else qs.filter(ends_on__isnull=True) | qs.filter(ends_on__gte=today)

    def perform_create(self, s):
        s.save(organisation=self.request.user.organisation, created_by=self.request.user)


from rest_framework.permissions import BasePermission


class _Poster(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and (u.is_superuser or user_roles(u) & {"admin", "hod", "council_member", "pastor"}))


class ReportView(APIView):
    """Weekly (elders, Council, Pastor) and monthly (Pastor, Patron, Council) reports.
    The Patron never sees speaker figures."""

    def get(self, request):
        period = request.query_params.get("period", "week")
        roles = user_roles(request.user) | ({"admin"} if request.user.is_superuser else set())
        allowed = {"week": {"elder", "council_member", "pastor", "admin"}, "month": {"pastor", "patron", "council_member", "admin"}}
        if not roles & allowed.get(period, set()):
            return Response({"detail": "Not available for your role."}, status=403)
        start, end = reports.period_dates(period, timezone.localdate(), request.query_params.get("month"))
        data = reports.build_report(request.user.organisation, start, end, include_speakers="patron" not in roles or bool(roles - {"patron"}))
        return Response(data)


@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def cron_reports(request):
    """Vercel Cron: emails the weekly report on Mondays and the monthly report on the 1st."""
    if not settings.CRON_SECRET or request.headers.get("Authorization") != f"Bearer {settings.CRON_SECRET}":
        return HttpResponse(status=401)
    from orgs.models import Organisation
    period = request.query_params.get("period", "week")
    to_roles = {"week": ["elder", "council_member", "pastor"], "month": ["pastor", "patron"]}[period]
    sent = 0
    for org in Organisation.objects.exclude(status="suspended"):
        start, end = reports.period_dates(period, timezone.localdate())
        text = lambda speakers: reports.as_text(reports.build_report(org, start, end, speakers), f"{org.display_name or org.name}: {period}ly report")
        from orgs.models import Assignment
        users = {a.user: a.position.role for a in Assignment.objects.active().filter(
            position__organisation=org, position__role__in=to_roles).select_related("user", "position")}
        for u, role in users.items():
            send_to_user(u, f"{period.title()}ly report", text(role != "patron"), prefer="email")
            sent += 1
    return JsonResponse({"sent": sent})
