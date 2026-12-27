from django.conf import settings
from django.db import models


class MessageLog(models.Model):
    """One row per SMS, WhatsApp or email sent. Used to bill message costs per organisation."""
    organisation = models.ForeignKey("orgs.Organisation", null=True, on_delete=models.SET_NULL, related_name="message_logs")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    channel = models.CharField(max_length=10)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class Heartbeat(models.Model):
    """Proof that a background job ran (for example the minute-by-minute timer check)."""
    name = models.CharField(max_length=40, unique=True)
    last_run = models.DateTimeField()
    detail = models.CharField(max_length=200, blank=True)
