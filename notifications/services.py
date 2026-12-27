"""Outgoing messages. Each sender logs instead of sending when its keys are not set."""
import logging

import requests
from django.conf import settings
from django.core.mail import EmailMessage

log = logging.getLogger(__name__)


def send_email(to, subject, body, attachments=None):
    msg = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [to])
    for name, data, mime in attachments or []:
        msg.attach(name, data, mime)
    msg.send(fail_silently=True)


def send_sms(phone, body):
    if not settings.AT_API_KEY:
        log.info("SMS (not configured) to %s: %s", phone, body)
        return
    requests.post("https://api.africastalking.com/version1/messaging",
                  headers={"apiKey": settings.AT_API_KEY, "Accept": "application/json"},
                  data={"username": settings.AT_USERNAME, "to": phone, "message": body}, timeout=10)


def _wa(payload):
    requests.post(f"https://graph.facebook.com/v20.0/{settings.WA_PHONE_ID}/messages",
                  headers={"Authorization": f"Bearer {settings.WA_TOKEN}"},
                  json={"messaging_product": "whatsapp", **payload}, timeout=10)


def send_whatsapp(number, body):
    if not settings.WA_TOKEN:
        log.info("WhatsApp (not configured) to %s: %s", number, body)
        return
    _wa({"to": number, "type": "text", "text": {"body": body}})


def send_whatsapp_buttons(number, body, buttons):
    """buttons: [(id, title)], up to 3, titles up to 20 characters."""
    if not settings.WA_TOKEN:
        log.info("WhatsApp buttons (not configured) to %s: %s %s", number, body, buttons)
        return
    _wa({"to": number, "type": "interactive", "interactive": {
        "type": "button", "body": {"text": body[:1000]},
        "action": {"buttons": [{"type": "reply", "reply": {"id": i, "title": t[:20]}} for i, t in buttons]}}})


def _record(user, channel):
    try:
        from core.models import MessageLog
        MessageLog.objects.create(organisation_id=user.organisation_id, user=user, channel=channel)
    except Exception:
        log.exception("Could not log message")


def send_to_user(user, subject, body, prefer=None, attachments=None):
    """Send on the preferred channel, falling back to email. Never raises."""
    channel = prefer or getattr(user, "preferred_channel", "email")
    try:
        if channel == "whatsapp" and (user.whatsapp_number or user.phone):
            send_whatsapp(user.whatsapp_number or user.phone, f"{subject}\n{body}")
        elif channel == "sms" and user.phone:
            send_sms(user.phone, f"{subject}: {body}")
        else:
            channel = "email"
            send_email(user.email, subject, body, attachments)
        _record(user, channel)
    except Exception:  # a failed message must never break an approval
        log.exception("Notification to user %s failed", user.pk)
