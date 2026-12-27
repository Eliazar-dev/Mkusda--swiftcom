from django.contrib import admin

from .models import Assignment, Organisation, Position, Unit

admin.site.register([Organisation, Unit, Position, Assignment])
