from django.core.management.base import BaseCommand

from apps.permissions.models import Permission, Role
from apps.permissions.registry import sync_roles


class Command(BaseCommand):
    help = "Create or update the permission catalogue and standard roles from registry.py."

    def handle(self, *args, **options):
        sync_roles(Permission, Role)
        self.stdout.write(self.style.SUCCESS("Permissions and roles synchronised."))
