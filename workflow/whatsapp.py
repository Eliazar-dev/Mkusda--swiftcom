"""WhatsApp Cloud API webhook: lets the Pastor approve or decline a speaker with one tap."""
import hashlib
import hmac
import json
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from notifications.services import send_whatsapp
from . import services

User = get_user_model()
log = logging.getLogger(__name__)


def _tail(n):
    return "".join(ch for ch in str(n) if ch.isdigit())[-9:]


def _user_for(number):
    t = _tail(number)
    for u in User.objects.filter(is_active=True).exclude(whatsapp_number="", phone=""):
        if t in (_tail(u.whatsapp_number), _tail(u.phone)):
            return u
    return None


@csrf_exempt
def webhook(request):
    if request.method == "GET":  # Meta's one-time verification
        ok = request.GET.get("hub.verify_token") == settings.WA_VERIFY_TOKEN and settings.WA_VERIFY_TOKEN
        return HttpResponse(request.GET.get("hub.challenge", ""), status=200 if ok else 403)
    if request.method != "POST":
        return HttpResponse(status=405)
    sig = request.headers.get("X-Hub-Signature-256", "")
    good = "sha256=" + hmac.new(settings.WA_APP_SECRET.encode(), request.body, hashlib.sha256).hexdigest()
    if not settings.WA_APP_SECRET or not hmac.compare_digest(sig, good):
        return HttpResponse(status=403)
    try:
        data = json.loads(request.body)
        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                for m in change.get("value", {}).get("messages", []):
                    reply = (m.get("interactive") or {}).get("button_reply")
                    if not reply or ":" not in reply["id"]:
                        continue
                    action, rid = reply["id"].split(":", 1)
                    user = _user_for(m["from"])  # only the registered Pastor number is accepted
                    try:
                        if not user:
                            raise services.WorkflowError("This number is not registered.")
                        services.act(int(rid), user, action, "Via WhatsApp")
                        send_whatsapp(m["from"], "Done. Thank you." if action == "approve" else "Declined. Thank you.")
                    except services.WorkflowError as e:
                        send_whatsapp(m["from"], f"Could not complete that: {e}")
    except Exception:
        log.exception("WhatsApp webhook error")
    return HttpResponse(status=200)
