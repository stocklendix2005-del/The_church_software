from django.apps import AppConfig
from django.db import DEFAULT_DB_ALIAS
from django.db.models.signals import post_migrate


def sync_roles_after_migrate(sender, using=DEFAULT_DB_ALIAS, **kwargs):
    """Seed/refresh the permission and role catalogue after every migrate.

    Runs for the test database too, so tests always see the standard roles.
    """
    from .models import Permission, Role
    from .registry import sync_roles

    sync_roles(Permission, Role, using=using)


class PermissionsConfig(AppConfig):
    name = "apps.permissions"
    verbose_name = "Roles and permissions"

    def ready(self):
        post_migrate.connect(sync_roles_after_migrate, sender=self)
