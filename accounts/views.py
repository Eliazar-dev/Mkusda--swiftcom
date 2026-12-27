from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from orgs.services import active_assignments
from . import services


def profile(user):
    positions = [{
        "position_id": a.position_id, "title": a.position.title, "role": a.position.role,
        "unit_id": a.position.unit_id, "unit_name": a.position.unit.name,
        "unit_kind": a.position.unit.kind, "acting": a.is_acting, "term_ends": a.end_date,
    } for a in active_assignments(user).select_related("position__unit")]
    org = user.organisation
    return {
        "id": user.id, "email": user.email, "full_name": user.full_name,
        "organisation": {"id": org.id, "name": org.display_name or org.name, "logo_url": org.logo_url, "plan": org.plan, "status": org.status, "powered_by": "Swiftcom"} if org else None,
        "positions": positions, "roles": sorted({p["role"] for p in positions}),
        "is_platform_admin": user.is_superuser,
    }


class LoginIn(serializers.Serializer):
    identifier = serializers.CharField()
    password = serializers.CharField()


class VerifyIn(serializers.Serializer):
    challenge_id = serializers.IntegerField()
    code = serializers.CharField(max_length=10)


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "login"

    def post(self, request):
        s = LoginIn(data=request.data)
        s.is_valid(raise_exception=True)
        user, challenge = services.start_login(**s.validated_data)
        # Same answer for a wrong user or a wrong password, so nobody can probe accounts.
        if not user:
            return Response({"detail": "Check your details and try again."}, status=400)
        if challenge is None:  # password-only email: sign straight in
            refresh = RefreshToken.for_user(user)
            return Response({"access": str(refresh.access_token), "refresh": str(refresh), "user": profile(user)})
        return Response({"challenge_id": challenge.id, "detail": "We sent you a 6-digit code."})


class VerifyView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "verify"

    def post(self, request):
        s = VerifyIn(data=request.data)
        s.is_valid(raise_exception=True)
        user = services.verify_code(s.validated_data["challenge_id"], s.validated_data["code"])
        if not user:
            return Response({"detail": "That code is wrong or has expired."}, status=400)
        refresh = RefreshToken.for_user(user)
        return Response({"access": str(refresh.access_token), "refresh": str(refresh), "user": profile(user)})


class ChangePasswordIn(serializers.Serializer):
    current_password = serializers.CharField()
    new_password = serializers.CharField(min_length=8)


class ChangePasswordView(APIView):
    def post(self, request):
        s = ChangePasswordIn(data=request.data)
        s.is_valid(raise_exception=True)
        u = request.user
        if not u.check_password(s.validated_data["current_password"]):
            return Response({"detail": "Your current password is wrong."}, status=400)
        u.set_password(s.validated_data["new_password"])
        u.save(update_fields=["password"])
        return Response({"detail": "Password changed."})


class MeView(APIView):
    def get(self, request):
        return Response(profile(request.user))
