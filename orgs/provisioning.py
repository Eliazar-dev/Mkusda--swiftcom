import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import Assignment, Organisation, Position, Unit

User = get_user_model()


@transaction.atomic
def provision_org(*, name, slug, admin_email, admin_name="Administrator", plan="starter", prefix=None, trial_days=30):
    """Create a new customer with the basic desks and an administrator. Returns (org, admin, temp_password).
    The administrator then adds departments, ministries and people from the admin screen."""
    org = Organisation.objects.create(
        name=name, slug=slug, display_name=name, reference_prefix=(prefix or slug[:8]).upper(),
        plan=plan, status="trial", trial_ends_at=timezone.now() + timedelta(days=trial_days))
    council = Unit.objects.create(organisation=org, kind="council", name="Council")
    pastor = Unit.objects.create(organisation=org, kind="pastor_desk", name="Pastors’ Desk")
    patron = Unit.objects.create(organisation=org, kind="patron_desk", name="Patron")
    admin_pos = Position.objects.create(organisation=org, unit=council, role="admin", title="Administrator")
    Position.objects.create(organisation=org, unit=pastor, role="pastor", title="Pastor")
    Position.objects.create(organisation=org, unit=patron, role="patron", title="Patron")
    temp = secrets.token_urlsafe(9)
    user = User.objects.create_user(admin_email, temp, full_name=admin_name, organisation=org, preferred_channel="email")
    Assignment.objects.create(position=admin_pos, user=user, start_date=timezone.localdate())
    return org, user, temp
