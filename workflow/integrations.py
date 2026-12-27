import logging

import requests
from django.conf import settings

from .models import RequestEvent

log = logging.getLogger(__name__)


def send_to_treasury(req):
    """Hand an approved treasury ticket to the church treasury system (when a webhook is set)."""
    if not settings.TREASURY_WEBHOOK_URL:
        log.info("Treasury webhook not configured; ticket %s stays in Swiftcom", req.reference)
        return
    payload = {"reference": req.reference, "department": req.origin_unit.name, "purpose": req.title,
               "amount": req.extra.get("amount"), "date_needed": req.extra.get("date_needed"),
               "approved_by": req.approved_by_name, "organisation": req.organisation.slug}
    try:
        r = requests.post(settings.TREASURY_WEBHOOK_URL, json=payload, timeout=8,
                          headers={"Authorization": f"Bearer {settings.TREASURY_WEBHOOK_TOKEN}"})
        note = f"HTTP {r.status_code}"
    except Exception as e:
        note = f"failed: {e.__class__.__name__}"
    RequestEvent.objects.create(request=req, action="sent_to_treasury", note=note)
