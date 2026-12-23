from django.contrib import admin

from .models import Church


@admin.register(Church)
class ChurchAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("name", "slug", "registration_number")
    # Status is read-only here on purpose: it changes through the platform page,
    # which records an audit entry. Newly created churches start as Pending.
    readonly_fields = ("id", "status", "member_counter", "created_at", "updated_at")
