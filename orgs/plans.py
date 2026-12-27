"""Plan limits. Names and numbers are placeholders to set when pricing is decided."""
from rest_framework.exceptions import ValidationError

PLANS = {
    "starter": {"max_users": 60, "max_units": 60, "whatsapp": False},
    "standard": {"max_users": 300, "max_units": 200, "whatsapp": True},
    "pro": {"max_users": 3000, "max_units": 1500, "whatsapp": True},
}


def check_limit(org, what, current):
    limit = PLANS.get(org.plan, PLANS["starter"])[f"max_{what}"]
    if current >= limit:
        raise ValidationError(f"Your {org.plan} plan allows {limit} {what}. Please upgrade to add more.")
