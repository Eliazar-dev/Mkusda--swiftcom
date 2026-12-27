from django.contrib import admin

from .models import Request, RequestEvent

admin.site.register([Request, RequestEvent])
