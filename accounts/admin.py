from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class DeskUserAdmin(UserAdmin):
    ordering = ("email",)
    list_display = ("email", "full_name", "organisation", "is_active")
    fieldsets = ((None, {"fields": ("email", "password")}),
                 ("Person", {"fields": ("full_name", "phone", "whatsapp_number", "preferred_channel", "organisation")}),
                 ("Access", {"fields": ("is_active", "is_staff", "is_superuser")}))
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "password1", "password2")}),)
    search_fields = ("email", "full_name", "phone")
