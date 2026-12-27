"""Swiftcom staff only: create and manage customer organisations."""
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.response import Response

from orgs.models import Organisation
from orgs.provisioning import provision_org
from .models import MessageLog
from .permissions import IsPlatformAdmin


def _row(o):
    month = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return {"id": o.id, "name": o.name, "slug": o.slug, "plan": o.plan, "status": o.status,
            "trial_ends_at": o.trial_ends_at, "custom_domain": o.custom_domain,
            "users": o.users.count(), "units": o.units.count(),
            "messages_this_month": MessageLog.objects.filter(organisation=o, created_at__gte=month).count()}


class PlatformOrgViewSet(viewsets.ViewSet):
    permission_classes = [IsPlatformAdmin]

    def list(self, request):
        return Response([_row(o) for o in Organisation.objects.order_by("name")])

    def create(self, request):
        d = request.data
        org, admin, temp = provision_org(name=d["name"], slug=d["slug"], admin_email=d["admin_email"],
                                         admin_name=d.get("admin_name", "Administrator"), plan=d.get("plan", "starter"),
                                         prefix=d.get("prefix"))
        return Response({**_row(org), "admin_email": admin.email, "temporary_password": temp}, status=201)

    def partial_update(self, request, pk=None):
        org = Organisation.objects.get(pk=pk)
        for f in ("plan", "status", "trial_ends_at", "custom_domain"):
            if f in request.data:
                setattr(org, f, request.data[f] or None if f == "trial_ends_at" else request.data[f])
        org.save()
        return Response(_row(org))
