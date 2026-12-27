import copy

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

DEFAULT_SETTINGS = {
    "timers": {"hod_hours": 7, "elder_hours": 5, "council_hours": 3},
    "quiet_hours": {"start": "22:00", "end": "06:00"},
    "urgent_days": 2,
    "poster": {"min_days": 7, "design_days": 3, "media_dept": "Multimedia", "comms_dept": "Communication"},
    "timezone": "Africa/Nairobi",
}


def default_settings():
    return copy.deepcopy(DEFAULT_SETTINGS)


def _merge(base, extra):
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


class Organisation(models.Model):
    """One customer of Swiftcom. MKUSDA is the first."""
    name = models.CharField(max_length=150)
    slug = models.SlugField(unique=True)
    display_name = models.CharField(max_length=150, blank=True, help_text="Name shown in the app")
    logo_url = models.URLField(blank=True)
    reference_prefix = models.CharField(max_length=12, default="ORG")
    settings = models.JSONField(default=default_settings, blank=True)
    labels = models.JSONField(default=dict, blank=True, help_text="Rename roles, e.g. council")
    plan = models.CharField(max_length=12, default="starter")
    status = models.CharField(max_length=10, default="trial", choices=[("trial", "Trial"), ("active", "Active"), ("suspended", "Suspended")])
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    custom_domain = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def cfg(self):
        return _merge(default_settings(), self.settings)

    def __str__(self):
        return self.name


class Unit(models.Model):
    KINDS = [("council", "Council"), ("elder_desk", "Elder desk"), ("department", "Department"),
             ("ministry", "Ministry"), ("pastor_desk", "Pastors’ desk"), ("patron_desk", "Patron desk")]
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="units")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    kind = models.CharField(max_length=12, choices=KINDS)
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=12, blank=True)
    logo_url = models.URLField(blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name

    def descendant_ids(self, include_self=True):
        ids = [self.id] if include_self else []
        frontier = [self.id]
        while frontier:
            frontier = list(Unit.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            ids += frontier
        return ids

    def department(self):
        if self.kind == "ministry":
            return self.parent
        return self if self.kind == "department" else None


class Position(models.Model):
    ROLES = [("admin", "Administrator"), ("ministry_head", "Ministry head"), ("hod", "Head of department"),
             ("elder", "Elder in charge"), ("council_member", "Council member"),
             ("pastor", "Pastor"), ("patron", "Patron")]
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="positions")
    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="positions")
    role = models.CharField(max_length=16, choices=ROLES)
    title = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.title} ({self.unit})"


class AssignmentQuerySet(models.QuerySet):
    def active(self, on=None):
        on = on or timezone.localdate()
        return (self.filter(start_date__lte=on, position__is_active=True, user__is_active=True)
                .filter(Q(end_date__isnull=True) | Q(end_date__gte=on)))


class Assignment(models.Model):
    """Who holds a position, and when. History is kept; nothing is deleted."""
    position = models.ForeignKey(Position, on_delete=models.CASCADE, related_name="assignments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assignments")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True, help_text="Term end, or the day they left")
    is_acting = models.BooleanField(default=False)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AssignmentQuerySet.as_manager()
    class Meta:
        ordering = ["-start_date"]
