"""Create a church together with its first administrator (Pastor).

Someone must already hold `membership.manage` before members can be approved, so
the very first administrator is created here instead of through the web workflow.
Platform superusers are created separately with `manage.py createsuperuser`.
"""
from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditAction
from apps.audit.services import record
from apps.churches.models import Church, ChurchStatus
from apps.members.models import Member, MembershipStatus
from apps.permissions.models import ChurchRoleAssignment, Permission, Role
from apps.permissions.registry import sync_roles


class Command(BaseCommand):
    help = "Create an ACTIVE church and its first administrator (role: Bishop / Pastor)."

    def add_arguments(self, parser):
        parser.add_argument("--church-name", required=True)
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", required=True)
        parser.add_argument("--first-name", default="")
        parser.add_argument("--last-name", default="")
        parser.add_argument("--password", help="Omit to be prompted (recommended).")

    def handle(self, *args, **options):
        User = get_user_model()
        if User.objects.filter(username__iexact=options["username"]).exists():
            raise CommandError("That username already exists.")
        password = options["password"] or getpass("Administrator password: ")
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError("; ".join(error.messages))

        with transaction.atomic():
            sync_roles(Permission, Role)
            church = Church.objects.create(
                name=options["church_name"], status=ChurchStatus.ACTIVE, member_counter=1
            )
            user = User.objects.create_user(
                username=options["username"],
                password=password,
                email=options["email"],
                first_name=options["first_name"],
                last_name=options["last_name"],
            )
            member = Member.objects.create(
                church=church,
                user=user,
                member_number="00001",
                status=MembershipStatus.APPROVED,
                approved_by=user,  # founding administrator; there is no earlier approver
                approved_at=timezone.now(),
                status_changed_at=timezone.now(),
            )
            assignment = ChurchRoleAssignment.objects.create(
                church=church, user=user, role=Role.objects.get(code="pastor"), assigned_by=user
            )
            record(AuditAction.USER_REGISTERED, actor=user, church=church, target=user,
                   metadata={"via": "bootstrap_church"})
            record(AuditAction.MEMBERSHIP_APPROVED, actor=user, church=church, target=member,
                   metadata={"via": "bootstrap_church", "member_number": member.member_number})
            record(AuditAction.ROLE_ASSIGNED, actor=user, church=church, target=assignment,
                   metadata={"role": "pastor", "via": "bootstrap_church"})

        self.stdout.write(self.style.SUCCESS(
            f"Created church '{church.name}' (/c/{church.slug}/) with administrator '{user.username}'."
        ))
