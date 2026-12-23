from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditAction, AuditLog
from apps.churches.models import Church, ChurchStatus
from apps.churches.services import change_church_status
from apps.members.models import MembershipStatus
from apps.permissions.checks import has_church_permission, user_permission_codenames
from apps.permissions.models import ChurchRoleAssignment, Role, SupportAccessGrant
from apps.permissions.registry import SUPPORT_ACCESS_PERMISSIONS
from apps.permissions.services import (
    assign_role,
    grant_support_access,
    remove_role,
    revoke_support_access,
)

from .helpers import (
    church_url,
    make_admin,
    make_approved_member,
    make_church,
    make_member,
    make_superuser,
    make_user,
)

ADMIN_PAGES = ["members:list", "permissions:roles", "churches:profile", "churches:admin_home"]


class RoleCatalogueTests(TestCase):
    def test_standard_roles_are_seeded_with_permissions(self):
        codes = {role.code for role in Role.objects.all()}
        self.assertEqual(codes, {"pastor", "finance_officer", "it_admin", "content_manager"})
        finance = Role.objects.get(code="finance_officer")
        self.assertEqual(
            set(finance.permissions.values_list("codename", flat=True)), {"finance.manage"}
        )


class AdminAccessTests(TestCase):
    def setUp(self):
        self.church = make_church()
        self.member = make_approved_member(self.church, "ordinary")

    def test_ordinary_members_cannot_use_admin_pages(self):
        self.client.force_login(self.member)
        for name in ADMIN_PAGES:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(church_url(name, self.church)).status_code, 403)

    def test_finance_officer_does_not_get_unrelated_privileges(self):
        finance = make_admin(self.church, "fin", role="finance_officer")
        self.assertTrue(has_church_permission(finance, self.church, "finance.manage"))
        for codename in ("membership.manage", "membership.view", "roles.assign", "church.manage"):
            self.assertFalse(has_church_permission(finance, self.church, codename), codename)
        self.client.force_login(finance)
        for name in ADMIN_PAGES:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(church_url(name, self.church)).status_code, 403)

    def test_content_manager_is_limited_to_content_permissions(self):
        manager = make_admin(self.church, "cm", role="content_manager")
        self.assertEqual(
            user_permission_codenames(manager, self.church), {"content.manage", "events.manage"}
        )

    def test_admin_home_shows_only_permitted_sections(self):
        it_admin = make_admin(self.church, "it", role="it_admin")
        self.client.force_login(it_admin)
        response = self.client.get(church_url("churches:admin_home", self.church))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, church_url("members:list", self.church))

    def test_admin_of_one_church_cannot_manage_another(self):
        other = make_church("Other Church")
        pastor_a = make_admin(self.church, "pastor_a")
        self.client.force_login(pastor_a)
        for name in ADMIN_PAGES:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(church_url(name, other)).status_code, 403)

    def test_unknown_church_is_404(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("members:home", kwargs={"church_slug": "no-such-church"}))
        self.assertEqual(response.status_code, 404)

    def test_anonymous_users_are_sent_to_login(self):
        response = self.client.get(church_url("members:list", self.church))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_role_permissions_do_not_work_once_membership_is_suspended(self):
        pastor = make_admin(self.church, "pastor")
        self.assertTrue(has_church_permission(pastor, self.church, "membership.manage"))
        pastor.memberships.update(status=MembershipStatus.SUSPENDED, status_reason="review")
        self.assertFalse(has_church_permission(pastor, self.church, "membership.manage"))


class RoleAssignmentTests(TestCase):
    def setUp(self):
        self.church = make_church()
        self.pastor = make_admin(self.church, "pastor")
        self.candidate = make_approved_member(self.church, "candidate")
        self.finance_role = Role.objects.get(code="finance_officer")

    def test_pastor_assigns_role_through_the_page(self):
        self.client.force_login(self.pastor)
        response = self.client.post(
            church_url("permissions:roles", self.church),
            {"user": str(self.candidate.pk), "role": self.finance_role.pk},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            ChurchRoleAssignment.objects.filter(
                church=self.church, user=self.candidate, role=self.finance_role
            ).exists()
        )
        self.assertTrue(has_church_permission(self.candidate, self.church, "finance.manage"))

    def test_unauthorised_assignments_are_rejected(self):
        ordinary = make_approved_member(self.church, "ordinary")
        finance = make_admin(self.church, "fin", role="finance_officer")
        for actor in (ordinary, finance):
            with self.subTest(actor=actor.username):
                with self.assertRaises(PermissionDenied):
                    assign_role(
                        actor=actor, church=self.church, user=self.candidate, role=self.finance_role
                    )
        self.assertFalse(ChurchRoleAssignment.objects.filter(user=self.candidate).exists())

    def test_member_cannot_assign_roles_through_the_page(self):
        self.client.force_login(make_approved_member(self.church, "ordinary"))
        response = self.client.post(
            church_url("permissions:roles", self.church),
            {"user": str(self.candidate.pk), "role": self.finance_role.pk},
        )
        self.assertEqual(response.status_code, 403)

    def test_no_privilege_escalation(self):
        it_admin = make_admin(self.church, "it", role="it_admin")
        for code in ("pastor", "finance_officer"):
            with self.subTest(role=code):
                with self.assertRaises(PermissionDenied):
                    assign_role(
                        actor=it_admin,
                        church=self.church,
                        user=self.candidate,
                        role=Role.objects.get(code=code),
                    )
        # ...but they may assign roles within their own authority.
        assign_role(
            actor=it_admin, church=self.church, user=self.candidate, role=Role.objects.get(code="it_admin")
        )

    def test_role_only_goes_to_approved_members(self):
        pending = make_user("pending")
        make_member(self.church, pending, MembershipStatus.PENDING)
        outsider = make_user("outsider")
        for user in (pending, outsider):
            with self.subTest(user=user.username):
                with self.assertRaises(ValidationError):
                    assign_role(
                        actor=self.pastor, church=self.church, user=user, role=self.finance_role
                    )

    def test_duplicate_assignment_is_refused(self):
        assign_role(actor=self.pastor, church=self.church, user=self.candidate, role=self.finance_role)
        with self.assertRaises(ValidationError):
            assign_role(
                actor=self.pastor, church=self.church, user=self.candidate, role=self.finance_role
            )

    def test_remove_role(self):
        assignment = assign_role(
            actor=self.pastor, church=self.church, user=self.candidate, role=self.finance_role
        )
        remove_role(actor=self.pastor, assignment=assignment)
        self.assertFalse(ChurchRoleAssignment.objects.filter(pk=assignment.pk).exists())

    def test_cannot_remove_own_role(self):
        own = ChurchRoleAssignment.objects.get(user=self.pastor)
        with self.assertRaises(ValidationError):
            remove_role(actor=self.pastor, assignment=own)

    def test_user_can_hold_different_roles_in_different_churches(self):
        other = make_church("Other Church")
        user = make_user("traveller")
        make_member(self.church, user)
        make_member(other, user)
        assign_role(actor=self.pastor, church=self.church, user=user, role=self.finance_role)
        self.assertIn("finance.manage", user_permission_codenames(user, self.church))
        self.assertEqual(user_permission_codenames(user, other), frozenset())


class SuperAdministratorTests(TestCase):
    def setUp(self):
        self.church = make_church()
        self.pastor = make_admin(self.church, "pastor")
        self.root = make_superuser()

    def test_superuser_has_no_automatic_church_access(self):
        self.assertEqual(user_permission_codenames(self.root, self.church), frozenset())
        self.client.force_login(self.root)
        for name in ADMIN_PAGES:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(church_url(name, self.church)).status_code, 403)
        self.assertEqual(self.client.get(church_url("members:home", self.church)).status_code, 403)

    def test_superuser_cannot_read_member_api(self):
        self.client.force_login(self.root)
        response = self.client.get(reverse("api_church_members", kwargs={"church_slug": self.church.slug}))
        self.assertEqual(response.status_code, 403)

    def test_django_admin_does_not_expose_church_data(self):
        from django.contrib import admin

        from apps.audit.models import AuditLog as Audit
        from apps.members.models import Member

        for model in (Member, Audit, ChurchRoleAssignment, SupportAccessGrant):
            self.assertNotIn(model, admin.site._registry)

    def test_support_access_is_limited_logged_and_revocable(self):
        grant = grant_support_access(
            actor=self.pastor, church=self.church, grantee=self.root, reason="Debug login issue", hours=2
        )
        self.assertEqual(user_permission_codenames(self.root, self.church), SUPPORT_ACCESS_PERMISSIONS)
        self.client.force_login(self.root)
        self.assertEqual(self.client.get(church_url("members:list", self.church)).status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.SUPPORT_ACCESS_USED).exists())
        # Read-only: no roles, no profile, no membership changes.
        self.assertEqual(self.client.get(church_url("permissions:roles", self.church)).status_code, 403)
        self.assertEqual(self.client.get(church_url("churches:profile", self.church)).status_code, 403)
        member = make_member(self.church, make_user("p"), MembershipStatus.PENDING)
        response = self.client.post(
            church_url("members:action", self.church, pk=member.pk, action="approve")
        )
        self.assertEqual(response.status_code, 403)

        revoke_support_access(actor=self.pastor, grant=grant)
        self.assertEqual(user_permission_codenames(self.root, self.church), frozenset())
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.SUPPORT_ACCESS_GRANTED).exists())
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.SUPPORT_ACCESS_REVOKED).exists())

    def test_expired_support_grant_gives_nothing(self):
        now = timezone.now()
        SupportAccessGrant.objects.create(
            church=self.church,
            grantee=self.root,
            granted_by=self.pastor,
            reason="old",
            created_at=now - timedelta(hours=3),
            expires_at=now - timedelta(hours=1),
        )
        self.assertEqual(user_permission_codenames(self.root, self.church), frozenset())

    def test_support_grant_applies_to_one_church_only(self):
        other = make_church("Other Church")
        grant_support_access(actor=self.pastor, church=self.church, grantee=self.root, reason="x", hours=1)
        self.assertEqual(user_permission_codenames(self.root, other), frozenset())

    def test_support_grant_rules(self):
        ordinary = make_approved_member(self.church, "ordinary")
        with self.assertRaises(PermissionDenied):  # only a church admin may authorise
            grant_support_access(actor=ordinary, church=self.church, grantee=self.root, reason="x", hours=1)
        with self.assertRaises(PermissionDenied):  # a superuser cannot authorise themselves
            grant_support_access(actor=self.root, church=self.church, grantee=self.root, reason="x", hours=1)
        with self.assertRaises(ValidationError):  # grantee must be a platform admin
            grant_support_access(actor=self.pastor, church=self.church, grantee=ordinary, reason="x", hours=1)
        with self.assertRaises(ValidationError):  # duration is capped
            grant_support_access(actor=self.pastor, church=self.church, grantee=self.root, reason="x", hours=500)
        with self.assertRaises(ValidationError):  # reason required
            grant_support_access(actor=self.pastor, church=self.church, grantee=self.root, reason=" ", hours=1)


class PlatformAdministrationTests(TestCase):
    def setUp(self):
        self.church = make_church()
        self.pastor = make_admin(self.church, "pastor")
        self.root = make_superuser()
        self.list_url = reverse("platform:churches")
        self.status_url = reverse("platform:church_status", kwargs={"pk": self.church.pk})

    def test_church_admins_cannot_use_platform_pages(self):
        self.client.force_login(self.pastor)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.client.post(self.status_url, {"status": "suspended"}).status_code, 403)
        self.church.refresh_from_db()
        self.assertEqual(self.church.status, ChurchStatus.ACTIVE)

    def test_anonymous_is_redirected_to_login(self):
        self.assertEqual(self.client.get(self.list_url).status_code, 302)

    def test_superuser_can_suspend_and_activate_church(self):
        self.client.force_login(self.root)
        self.assertEqual(self.client.get(self.list_url).status_code, 200)
        self.client.post(self.status_url, {"status": "suspended"})
        self.church.refresh_from_db()
        self.assertEqual(self.church.status, ChurchStatus.SUSPENDED)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.CHURCH_SUSPENDED).exists())
        # A suspended church's own administrators lose their permissions.
        self.assertFalse(has_church_permission(self.pastor, self.church, "membership.manage"))
        self.client.post(self.status_url, {"status": "active"})
        self.church.refresh_from_db()
        self.assertEqual(self.church.status, ChurchStatus.ACTIVE)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.CHURCH_ACTIVATED).exists())

    def test_invalid_status_value_is_refused(self):
        with self.assertRaises(ValidationError):
            change_church_status(actor=self.root, church=self.church, new_status="bogus")

    def test_service_requires_superuser(self):
        with self.assertRaises(PermissionDenied):
            change_church_status(actor=self.pastor, church=self.church, new_status="suspended")
        self.assertEqual(Church.objects.get(pk=self.church.pk).status, ChurchStatus.ACTIVE)
