from rest_framework.permissions import BasePermission

from orgs.services import user_roles


class IsOrgAdmin(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and (u.is_superuser or "admin" in user_roles(u)))


class IsPlatformAdmin(BasePermission):
    """Swiftcom staff only (Django superusers)."""
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superuser)


class OrgIsActive(BasePermission):
    """A suspended organisation, or one whose trial has ended, can read but not change anything."""
    message = "This organisation’s subscription is not active. Please contact Swiftcom."

    def has_permission(self, request, view):
        from django.utils import timezone
        u = request.user
        org = getattr(u, "organisation", None) if u and u.is_authenticated else None
        if not org or request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        if org.status == "suspended":
            return False
        return not (org.status == "trial" and org.trial_ends_at and org.trial_ends_at < timezone.now())
