from django.urls import path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from accounts.views import ChangePasswordView, LoginView, MeView, VerifyView
from orgs.views import OrgView, PositionViewSet, UnitViewSet, UserViewSet
from core.platform import PlatformOrgViewSet
from core.views import health
from workflow import whatsapp
from workflow.views import (AnnouncementViewSet, DeliveryViewSet, LoopRuleViewSet, ReportView, RequestViewSet,
                            VerifyLetterView, cron_escalate, cron_reports)

router = DefaultRouter()
router.register("requests", RequestViewSet, basename="request")
router.register("units", UnitViewSet, basename="unit")
router.register("positions", PositionViewSet, basename="position")
router.register("users", UserViewSet, basename="user")
router.register("loop-rules", LoopRuleViewSet, basename="loop-rule")
router.register("deliveries", DeliveryViewSet, basename="delivery")
router.register("announcements", AnnouncementViewSet, basename="announcement")
router.register("platform/organisations", PlatformOrgViewSet, basename="platform-org")

urlpatterns = [
    path("auth/login/", LoginView.as_view()),
    path("auth/verify/", VerifyView.as_view()),
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("auth/change-password/", ChangePasswordView.as_view()),
    path("me/", MeView.as_view()),
    path("org/", OrgView.as_view()),
    path("verify/<path:reference>/", VerifyLetterView.as_view()),
    path("health/", health),
    path("cron/escalate/", cron_escalate),
    path("cron/reports/", cron_reports),
    path("reports/", ReportView.as_view()),
    path("whatsapp/webhook/", whatsapp.webhook),
] + router.urls
