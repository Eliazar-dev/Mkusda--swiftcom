from django.conf import settings
from django.db import models
from django.db.models import Q

from orgs.models import Organisation, Unit


class Request(models.Model):
    KINDS = [("letter", "Letter"), ("speaker", "Speaker"), ("treasury", "Treasury ticket"), ("poster", "Poster")]
    STATUSES = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"),
                ("referred", "Referred to Churchboard"), ("changes", "Changes requested")]
    LEVELS = [("media", "Multimedia"), ("hod", "HOD"), ("elder", "Elder"), ("council", "Council"), ("pastor", "Pastor"),
              ("churchboard", "Churchboard"), ("done", "Done")]
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="requests")
    kind = models.CharField(max_length=10, choices=KINDS, default="letter")
    theme = models.CharField(max_length=40, default="general")
    title = models.CharField(max_length=200)
    note = models.TextField(blank=True)
    file_url = models.URLField(blank=True)
    event_date = models.DateField(null=True, blank=True)
    extra = models.JSONField(default=dict, blank=True, help_text="Speaker details, amount, and so on")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requests")
    origin_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="requests_out")
    current_unit = models.ForeignKey(Unit, null=True, blank=True, on_delete=models.SET_NULL, related_name="requests_in")
    level = models.CharField(max_length=12, choices=LEVELS)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending")
    level_started_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    overdue_reminders = models.PositiveSmallIntegerField(default=0)
    needs_churchboard = models.BooleanField(default=False, help_text="Event is next month")
    reference = models.CharField(max_length=40, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    approved_by_name = models.CharField(max_length=150, blank=True)
    approved_by_title = models.CharField(max_length=150, blank=True, help_text="Title at the time")
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["organisation", "reference"], condition=~Q(reference=""),
                                               name="unique_reference_per_org")]
        indexes = [models.Index(fields=["status", "due_at"])]

    def __str__(self):
        return self.title


class RequestEvent(models.Model):
    """Append-only audit trail. Never edited or deleted."""
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=30)
    from_level = models.CharField(max_length=12, blank=True)
    to_level = models.CharField(max_length=12, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class LoopRule(models.Model):
    """Share a request with another department when something happens to it."""
    EVENTS = [("submitted", "When sent"), ("approved", "When approved")]
    MODES = [("notify", "Notify"), ("copy", "Copy"), ("action", "Action with a deadline")]
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="loop_rules")
    name = models.CharField(max_length=120)
    on_event = models.CharField(max_length=10, choices=EVENTS, default="approved")
    kind = models.CharField(max_length=10, blank=True, help_text="Blank means any type")
    theme = models.CharField(max_length=40, blank=True, help_text="Blank means any theme")
    target_unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="+")
    mode = models.CharField(max_length=8, choices=MODES, default="notify")
    action_hours = models.PositiveSmallIntegerField(default=24)
    is_active = models.BooleanField(default=True)


class LoopDelivery(models.Model):
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="deliveries")
    rule = models.ForeignKey(LoopRule, null=True, on_delete=models.SET_NULL, related_name="+")
    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="deliveries")
    mode = models.CharField(max_length=8)
    due_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Announcement(models.Model):
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="announcements")
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    unit = models.ForeignKey(Unit, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Blank means everyone")
    starts_on = models.DateField(default=None, null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
