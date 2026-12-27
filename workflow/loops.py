from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from notifications.services import send_to_user
from orgs.services import holders
from .models import LoopDelivery, LoopRule

LABEL = {"notify": "For your information", "copy": "Copy for your records", "action": "Needs your action"}


def apply_loops(req, event):
    """Share `req` with other departments according to the organisation's loop rules."""
    for rule in LoopRule.objects.filter(organisation=req.organisation, is_active=True, on_event=event).select_related("target_unit"):
        if (rule.kind and rule.kind != req.kind) or (rule.theme and rule.theme != req.theme):
            continue
        due = timezone.now() + timedelta(hours=rule.action_hours) if rule.mode == "action" else None
        LoopDelivery.objects.create(request=req, rule=rule, unit=rule.target_unit, mode=rule.mode, due_at=due)
        users = list(holders(rule.target_unit, ["hod"]))
        subject = f"{LABEL[rule.mode]}: {req.title}"
        body = f"From {req.origin_unit.name}." + (f" Reference {req.reference}." if req.reference else "")
        transaction.on_commit(lambda us=users, s=subject, b=body: [send_to_user(u, s, b) for u in us])
