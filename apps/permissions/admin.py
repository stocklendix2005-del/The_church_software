from django.contrib import admin

from .models import Permission, Role

# ChurchRoleAssignment and SupportAccessGrant are intentionally NOT registered here:
# they are church data and must only change through audited services.


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ("codename", "description")
    readonly_fields = ("codename",)


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("name", "code")
    filter_horizontal = ("permissions",)
