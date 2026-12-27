from django.conf import settings
from django.urls import include, path

from core.views import home

urlpatterns = [path("", home), path("api/", include("core.urls"))]
if "django.contrib.admin" in settings.INSTALLED_APPS:  # off by default; the React app is the admin
    from django.contrib import admin
    urlpatterns.append(path("admin/", admin.site.urls))
