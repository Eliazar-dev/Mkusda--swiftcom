import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from notifications.services import send_to_user, send_whatsapp_buttons
from orgs.models import Organisation, Unit
from orgs.services import active_assignments, holders, user_roles
from . import integrations, loops, rules, timing
from .models import Request, RequestEvent

log = logging.getLogger(__name__)
SPEAKER_FIELDS = ["speaker_name", "speaker_phone", "speaker_church", "local_pastor_name",
                  "local_pastor_phone", "service"]


class WorkflowError(Exception):
    pass


def _dept_by_name(org, name):
    return Unit.objects.filter(organisation=org, kind="department", name__iexact=name, is_active=True).first()


def _unit_for_level(req, level):
    org = req.organisation
    if level == "media":
        return _dept_by_name(org, org.cfg()["poster"]["media_dept"])
    dept = req.origin_unit.department()
    if level == "hod":
        return dept
    if level == "elder":
        return dept.parent if dept else None
    if level == "council":
        return Unit.objects.filter(organisation=org, kind="council").first()
    if level == "pastor":
        return Unit.objects.filter(organisation=org, kind="pastor_desk").first()
    return None


def _hours_for(level, cfg):
    return cfg["poster"]["design_days"] * 24 if level == "media" else cfg["timers"].get(f"{level}_hours")


def _speaker_line(req):
    x = req.extra
    return (f"{x.get('speaker_name')} ({x.get('speaker_church')}), {x.get('service')}"
            f"{', ' + req.event_date.strftime('%d %b') if req.event_date else ''}. "
            f"Local pastor: {x.get('local_pastor_name')} {x.get('local_pastor_phone')}.")


def _notify_level(req, level):
    users = list(holders(req.current_unit, [rules.LEVEL_ROLES[level]])) if req.current_unit else []
    subject = f"Needs you: {req.title}"
    body = f"{req.origin_unit.name} sent a {req.get_kind_display().lower()} for your decision."

    def send():
        for u in users:
            number = u.whatsapp_number or u.phone
            if level == "pastor" and number:
                send_whatsapp_buttons(number, f"{subject}\n{_speaker_line(req)}",
                                      [(f"approve:{req.id}", "Approve"), (f"reject:{req.id}", "Decline")])
            send_to_user(u, subject, body)
    transaction.on_commit(send)


def _enter_level(req, level, actor, action, note=""):
    cfg = req.organisation.cfg()
    now = timezone.now()
    hours = _hours_for(level, cfg)
    due = None
    if hours:
        hours = timing.effective_hours(hours, req.event_date, timezone.localdate(), cfg["urgent_days"])
        due = timing.add_active_hours(now, hours, cfg["quiet_hours"]["start"], cfg["quiet_hours"]["end"], cfg["timezone"])
    prev = req.level
    req.level, req.status = level, "pending"
    req.current_unit = _unit_for_level(req, level)
    req.level_started_at, req.due_at, req.overdue_reminders = now, due, 0
    req.save()
    RequestEvent.objects.create(request=req, actor=actor, action=action, from_level=prev, to_level=level, note=note)
    _notify_level(req, level)


def _validate(kind, title, extra):
    if not str(title).strip():
        raise WorkflowError("A title is required.")
    if kind == "speaker":
        missing = [f for f in SPEAKER_FIELDS if not str(extra.get(f, "")).strip()]
        if missing:
            raise WorkflowError("Missing speaker details: " + ", ".join(missing))
    if kind == "treasury":
        try:
            ok = float(extra.get("amount", 0)) > 0
        except (TypeError, ValueError):
            ok = False
        if not ok:
            raise WorkflowError("Enter an amount above zero.")
        if not extra.get("date_needed"):
            raise WorkflowError("Enter the date the money is needed.")


def _must_hold(user, unit, roles=("ministry_head", "hod")):
    if not active_assignments(user).filter(position__unit=unit, position__role__in=roles).exists():
        raise WorkflowError("You cannot send requests for this unit.")


def _parse_date(d):
    if not d or hasattr(d, "year"):
        return d or None
    from datetime import date
    return date.fromisoformat(d)


@transaction.atomic
def submit_request(*, user, origin_unit, kind, title, theme="general", event_date=None,
                   note="", file_url="", extra=None):
    if kind not in ("letter", "speaker", "treasury"):
        raise WorkflowError("Unknown request type.")
    extra, event_date = extra or {}, _parse_date(event_date)
    _validate(kind, title, extra)
    _must_hold(user, origin_unit)
    req = Request.objects.create(
        organisation=origin_unit.organisation, kind=kind, theme=theme, title=title, note=note,
        file_url=file_url, event_date=event_date, extra=extra, created_by=user, origin_unit=origin_unit,
        level=rules.start_level(kind, origin_unit.kind),
        needs_churchboard=timing.is_next_month(event_date, timezone.localdate()))
    _enter_level(req, req.level, user, "submitted")
    loops.apply_loops(req, "submitted")
    return req


@transaction.atomic
def submit_poster_request(*, user, origin_unit, title, event_date, extra=None, note="", acknowledge_late=False):
    """A department asks Multimedia for a poster. Under 7 days: allowed, but with a warning."""
    event_date = _parse_date(event_date)
    if not event_date:
        raise WorkflowError("Enter the event date.")
    _validate("poster", title, {})
    _must_hold(user, origin_unit)
    org = origin_unit.organisation
    days = timing.days_until(event_date, timezone.localdate())
    late = days < org.cfg()["poster"]["min_days"]
    if late and not acknowledge_late:
        raise WorkflowError(f"This event is {days} days away. The poster may be delayed because of late "
                            "submission. Confirm to send it anyway.")
    req = Request.objects.create(organisation=org, kind="poster", theme="poster", title=title, note=note,
                                 event_date=event_date, extra={**(extra or {}), "late": late, "days_left": days},
                                 created_by=user, origin_unit=origin_unit, level="media")
    _enter_level(req, "media", user, "requested")
    return req


@transaction.atomic
def submit_poster_upload(*, user, media_unit, title, event_date, file_url, extra=None):
    """Multimedia uploads a finished poster. It skips the request step and goes to the Council."""
    if not file_url:
        raise WorkflowError("Upload the poster file.")
    _validate("poster", title, {})
    _must_hold(user, media_unit, roles=("hod",))
    req = Request.objects.create(organisation=media_unit.organisation, kind="poster", theme="poster", title=title,
                                 event_date=_parse_date(event_date), file_url=file_url,
                                 extra={**(extra or {}), "versions": [{"url": file_url, "by": user.full_name}]},
                                 created_by=user, origin_unit=media_unit, level="council")
    _enter_level(req, "council", user, "uploaded")
    return req


def can_act(user, req):
    if not req.current_unit_id or req.level not in rules.LEVEL_ROLES:
        return False
    return active_assignments(user).filter(
        position__unit=req.current_unit, position__role=rules.LEVEL_ROLES[req.level]).exists()


def _next_reference(org, unit):
    Organisation.objects.select_for_update().get(pk=org.pk)  # serialise numbering
    year = timezone.localdate().year
    seq = Request.objects.filter(organisation=org, closed_at__year=year, status="approved").count() + 1
    dept = unit.department()
    code = (dept.code if dept and dept.code else "GEN").upper()
    return f"{org.reference_prefix}/{code}/{year}/{seq:04d}"


def _email_approval(req):
    attachments = []
    try:
        from .stamp import stamped_pdf
        attachments = [(f"{req.reference.replace('/', '-')}.pdf", stamped_pdf(req), "application/pdf")]
    except Exception:
        log.exception("Could not build stamped PDF for request %s", req.pk)
    send_to_user(req.created_by, f"Approved: {req.title}",
                 f"“{req.title}” was approved. Reference {req.reference}.", prefer="email", attachments=attachments)


def _close(req, status, user, action, note):
    prev = req.level
    req.status, req.closed_at, req.due_at, req.current_unit = status, timezone.now(), None, None
    if status == "approved":
        pos = active_assignments(user).filter(position__role=rules.LEVEL_ROLES[prev]).select_related("position").first()
        req.reference = _next_reference(req.organisation, req.origin_unit)
        req.approved_by, req.approved_by_name = user, user.full_name or user.email
        req.approved_by_title = pos.position.title if pos else ""
    req.save()
    RequestEvent.objects.create(request=req, actor=user, action=action, from_level=prev, to_level="done", note=note)
    if status == "approved":
        loops.apply_loops(req, "approved")
        transaction.on_commit(lambda: _email_approval(req))
        if req.kind == "treasury":
            transaction.on_commit(lambda: integrations.send_to_treasury(req))
        return
    verb = {"rejected": "rejected", "changes": "sent back for changes"}[status]
    body = f"“{req.title}” was {verb}." + (f" Note: {note}" if note else "")
    creator = req.created_by
    transaction.on_commit(lambda: send_to_user(creator, f"Your request was {verb}", body))


@transaction.atomic
def act(request_id, user, action, note="", file_url=""):
    req = Request.objects.select_for_update().select_related("organisation", "origin_unit").get(pk=request_id)
    if req.status != "pending":
        raise WorkflowError("This request is already closed.")
    if not can_act(user, req):
        raise WorkflowError("It is not with you.")
    if action not in rules.ACTIONS.get((req.kind, req.level), set()):
        raise WorkflowError("That action is not allowed at this step.")
    if action == "forward":
        _enter_level(req, rules.next_level(req.kind, req.level), user, "forwarded", note)
    elif action == "upload":
        if not file_url:
            raise WorkflowError("Upload the poster file.")
        req.file_url = file_url
        req.extra = {**req.extra, "versions": [*req.extra.get("versions", []),
                                                {"url": file_url, "by": user.full_name, "at": timezone.now().isoformat()}]}
        _enter_level(req, "council", user, "uploaded", note)
    elif action == "request_changes" and req.kind == "poster":
        _enter_level(req, "media", user, "changes_requested", note)  # back to Multimedia, not closed
    elif action == "approve":
        _close(req, "approved", user, "approved", note)
    elif action == "reject":
        _close(req, "rejected", user, "rejected", note)
    elif action in ("request_changes", "send_back"):
        _close(req, "changes", user, action, note)
    elif action == "refer_churchboard":
        prev = req.level
        req.status, req.level, req.current_unit, req.due_at = "referred", "churchboard", None, None
        req.closed_at = timezone.now()
        req.save()
        RequestEvent.objects.create(request=req, actor=user, action=action, from_level=prev, to_level="churchboard", note=note)
        creator = req.created_by
        transaction.on_commit(lambda: send_to_user(creator, "Referred to the Churchboard", f"“{req.title}” was referred to the Churchboard."))
    return req


@transaction.atomic
def resubmit(request_id, user, note=""):
    req = Request.objects.select_for_update().select_related("organisation", "origin_unit").get(pk=request_id)
    if req.status != "changes" or req.created_by_id != user.id:
        raise WorkflowError("Only the sender can resend a request that was sent back.")
    req.status, req.closed_at = "pending", None
    if req.kind == "poster":
        media = _dept_by_name(req.organisation, req.organisation.cfg()["poster"]["media_dept"])
        level = "council" if req.origin_unit.department() == media else "media"
    else:
        level = rules.start_level(req.kind, req.origin_unit.kind)
    _enter_level(req, level, user, "resubmitted", note)
    return req


def escalate_overdue(now=None):
    """Called every minute by Vercel Cron. Moves overdue requests up a level.
    At the top of a chain (or where moving up makes no sense) it sends a reminder instead."""
    now = now or timezone.now()
    ids = list(Request.objects.filter(status="pending", due_at__isnull=False, due_at__lte=now).values_list("id", flat=True))
    moved = 0
    for rid in ids:
        with transaction.atomic():
            req = (Request.objects.select_for_update(skip_locked=True).select_related("organisation", "origin_unit")
                   .filter(pk=rid, status="pending", due_at__lte=now).first())
            if not req:
                continue
            nxt = None if (req.kind, req.level) in rules.NO_ESCALATE else rules.next_level(req.kind, req.level)
            if nxt:
                _enter_level(req, nxt, None, "auto_escalated", "Time ran out")
            else:
                cfg = req.organisation.cfg()
                hours = 24 if req.level == "media" else (cfg["timers"].get(f"{req.level}_hours") or 3)
                req.overdue_reminders += 1
                req.due_at = timing.add_active_hours(now, hours, cfg["quiet_hours"]["start"], cfg["quiet_hours"]["end"], cfg["timezone"])
                req.save(update_fields=["overdue_reminders", "due_at"])
                RequestEvent.objects.create(request=req, action="reminder", from_level=req.level, to_level=req.level)
                users = list(holders(req.current_unit, [rules.LEVEL_ROLES[req.level]])) if req.current_unit else []
                transaction.on_commit(lambda us=users, t=req.title: [send_to_user(u, f"Still waiting: {t}", "This request is overdue. Please act on it.") for u in us])
            moved += 1
    return moved


def visible_requests(user):
    qs = Request.objects.filter(organisation_id=user.organisation_id)
    assigns = list(active_assignments(user).select_related("position__unit"))
    roles = {a.position.role for a in assigns}
    if "admin" in roles or user.is_superuser:
        return qs
    q = Q(created_by=user)
    for a in assigns:
        role, unit = a.position.role, a.position.unit
        if role in ("ministry_head", "hod", "elder"):
            ids = unit.descendant_ids()
            q |= Q(origin_unit_id__in=ids) | Q(current_unit_id__in=ids)
        elif role == "council_member":
            q |= Q(events__to_level="council")
        elif role == "pastor":
            q |= Q(kind="speaker", events__to_level="pastor")
    return qs.filter(q).distinct()


def sees_timers(user):
    return bool(user_roles(user) & {"hod", "elder", "council_member", "pastor", "admin"}) or user.is_superuser
