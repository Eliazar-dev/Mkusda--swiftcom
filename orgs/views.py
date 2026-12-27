from datetime import date

from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsOrgAdmin
from django.db.models import Q

from .models import Organisation, Position, Unit
from .plans import check_limit
from . import services

User = get_user_model()


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ["id", "parent", "kind", "name", "code", "logo_url", "is_active", "sort_order"]


class PositionSerializer(serializers.ModelSerializer):
    holder = serializers.SerializerMethodField()

    class Meta:
        model = Position
        fields = ["id", "unit", "role", "title", "is_active", "holder"]

    def get_holder(self, p):
        a = p.assignments.active().select_related("user").first()
        return {"id": a.user_id, "name": a.user.full_name or a.user.email, "acting": a.is_acting,
                "term_ends": a.end_date} if a else None


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "phone", "whatsapp_number", "preferred_channel", "is_active", "password"]

    def create(self, data):
        pw = data.pop("password", None)
        org = self.context["request"].user.organisation
        check_limit(org, "users", User.objects.filter(organisation=org).count())
        return User.objects.create_user(organisation=org, password=pw, **data)

    def update(self, instance, data):
        pw = data.pop("password", None)
        for k, v in data.items():
            setattr(instance, k, v)
        if pw:
            instance.set_password(pw)
        instance.save()
        return instance


class OrgScoped:
    """Restrict every query to the signed-in user's organisation."""
    def get_queryset(self):
        return super().get_queryset().filter(organisation_id=self.request.user.organisation_id)


class UnitViewSet(OrgScoped, viewsets.ModelViewSet):
    queryset = Unit.objects.all()
    serializer_class = UnitSerializer
    pagination_class = None

    def get_permissions(self):
        return [IsAuthenticated()] if self.action in ("list", "retrieve") else [IsOrgAdmin()]

    def perform_create(self, s):
        org = self.request.user.organisation
        check_limit(org, "units", Unit.objects.filter(organisation=org).count())
        s.save(organisation=org)

    @action(detail=False, methods=["post"], url_path="import")
    def import_units(self, request):
        """Bulk add. Body: {"rows": [{"kind","name","parent","code"}]} or {"csv": "kind,name,parent,code\n..."}.
        `parent` is the name of an existing unit (or one earlier in the list)."""
        import csv, io
        rows = request.data.get("rows") or list(csv.DictReader(io.StringIO(request.data.get("csv", ""))))
        org, made = request.user.organisation, 0
        for r in rows:
            check_limit(org, "units", Unit.objects.filter(organisation=org).count())
            parent = Unit.objects.filter(organisation=org, name=r.get("parent", "").strip()).first() if r.get("parent") else None
            Unit.objects.get_or_create(organisation=org, name=r["name"].strip(), parent=parent,
                                       defaults={"kind": r["kind"].strip(), "code": r.get("code", "").strip()})
            made += 1
        return Response({"imported": made})

    def destroy(self, request, *a, **kw):  # switch off instead of deleting, to keep history
        unit = self.get_object()
        unit.is_active = False
        unit.save(update_fields=["is_active"])
        return Response(status=204)


class PositionViewSet(OrgScoped, viewsets.ModelViewSet):
    queryset = Position.objects.select_related("unit")
    serializer_class = PositionSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        return [IsAuthenticated()] if self.action in ("list", "retrieve") else [IsOrgAdmin()]

    def perform_create(self, s):
        s.save(organisation=self.request.user.organisation)

    @action(detail=True, methods=["post"])
    def replace(self, request, pk=None):
        """Body: {user_id, start_date?, acting?}. Pending items follow the position."""
        pos = self.get_object()
        user = get_object_or_404(User, pk=request.data.get("user_id"), organisation=request.user.organisation)
        start = date.fromisoformat(request.data["start_date"]) if request.data.get("start_date") else None
        user.is_active = True
        user.save(update_fields=["is_active"])
        services.replace_holder(pos, user, start, by=request.user, acting=bool(request.data.get("acting")))
        return Response(PositionSerializer(pos).data)

    @action(detail=True, methods=["post"])
    def end_term(self, request, pk=None):
        pos = self.get_object()
        end = date.fromisoformat(request.data["end_date"]) if request.data.get("end_date") else None
        services.end_term(pos, end, by=request.user)
        return Response(PositionSerializer(pos).data)


class UserViewSet(OrgScoped, viewsets.ModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsOrgAdmin]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return User.objects.filter(organisation_id=self.request.user.organisation_id)


class OrgView(APIView):
    """GET is public (branding for the sign-in page): /api/org/?slug=mkusda. PATCH is admin only."""
    def get_permissions(self):
        return [AllowAny()] if self.request.method == "GET" else [IsOrgAdmin()]

    def _org(self, request):
        if request.user and request.user.is_authenticated and request.user.organisation_id:
            return request.user.organisation
        q = request.query_params
        return get_object_or_404(Organisation, Q(slug=q.get("slug", "-")) | Q(custom_domain=q.get("domain", "-")))

    def get(self, request):
        o = self._org(request)
        data = {"name": o.display_name or o.name, "logo_url": o.logo_url, "powered_by": "Swiftcom"}
        if request.user and request.user.is_authenticated:
            data.update(settings=o.cfg(), labels=o.labels)
        return Response(data)

    def patch(self, request):
        o = request.user.organisation
        for f in ("display_name", "logo_url"):
            if f in request.data:
                setattr(o, f, request.data[f])
        if "settings" in request.data:
            o.settings = {**(o.settings or {}), **request.data["settings"]}
        if "labels" in request.data:
            o.labels = request.data["labels"]
        o.save()
        return self.get(request)
