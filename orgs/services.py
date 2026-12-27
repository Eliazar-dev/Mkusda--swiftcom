from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import Assignment, Position

User = get_user_model()


def active_assignments(user):
    return Assignment.objects.active().filter(user=user)


def user_roles(user):
    return {a.position.role for a in active_assignments(user).select_related("position")}


def holders(unit, roles):
    """Users who currently hold one of `roles` at `unit`."""
    ids = (Assignment.objects.active()
           .filter(position__unit=unit, position__role__in=roles).values_list("user_id", flat=True))
    return User.objects.filter(id__in=ids)


@transaction.atomic
def replace_holder(position, new_user, start_date=None, by=None, acting=False, note=""):
    """End the current holder(s) and put `new_user` in. Requests are routed by position,
    so pending items move to the new person automatically and timers are not reset."""
    start = start_date or timezone.localdate()
    if not acting:
        for a in position.assignments.active(start):
            a.end_date = start - timedelta(days=1)
            a.save(update_fields=["end_date"])
            _deactivate_if_orphaned(a.user, start)
    return Assignment.objects.create(position=position, user=new_user, start_date=start,
                                     is_acting=acting, note=note, created_by=by)


@transaction.atomic
def end_term(position, end_date=None, by=None):
    end = end_date or timezone.localdate()
    for a in position.assignments.active(end):
        a.end_date = end
        a.save(update_fields=["end_date"])
        _deactivate_if_orphaned(a.user, end + timedelta(days=1))


def _deactivate_if_orphaned(user, on):
    """Someone with no remaining position loses access at once. The account is kept."""
    if user.is_superuser:
        return
    if not Assignment.objects.active(on).filter(user=user).exists():
        user.is_active = False
        user.save(update_fields=["is_active"])
