import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from notifications.services import send_to_user
from .models import LoginCode

User = get_user_model()
CODE_TTL = timedelta(minutes=5)
MAX_ATTEMPTS = 5


def _hash(code):
    return hashlib.sha256(f"{settings.SECRET_KEY}:{code}".encode()).hexdigest()


def find_user(identifier):
    identifier = identifier.strip()
    return User.objects.filter(Q(email__iexact=identifier) | Q(phone=identifier)).first()


def start_login(identifier, password):
    """Step 1: check the password, then send a 6-digit code.
    Returns (user, challenge); challenge is None for PASSWORD_ONLY_EMAILS (no code needed)."""
    user = find_user(identifier)
    if not user or not user.is_active or not user.check_password(password):
        return None, None
    if user.email.lower() in settings.PASSWORD_ONLY_EMAILS:
        return user, None
    code = f"{secrets.randbelow(10 ** 6):06d}"
    challenge = LoginCode.objects.create(
        user=user, code_hash=_hash(code), expires_at=timezone.now() + CODE_TTL)
    send_to_user(user, "Your sign-in code", f"Your code is {code}. It expires in 5 minutes.")
    return user, challenge


def verify_code(challenge_id, code):
    """Step 2: returns the user if the code is right, otherwise None."""
    challenge = LoginCode.objects.select_related("user").filter(pk=challenge_id, used=False).first()
    if not challenge or challenge.expires_at < timezone.now() or challenge.attempts >= MAX_ATTEMPTS:
        return None
    challenge.attempts += 1
    if not hmac.compare_digest(challenge.code_hash, _hash(str(code).strip())):
        challenge.save(update_fields=["attempts"])
        return None
    challenge.used = True
    challenge.save(update_fields=["used", "attempts"])
    return challenge.user if challenge.user.is_active else None
