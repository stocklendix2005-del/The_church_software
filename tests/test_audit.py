import json

from django.contrib import admin
from django.test import TestCase
from django.urls import reverse

from apps.audit.models import AuditAction, AuditLog, ImmutableAuditError
from apps.audit.services import record
from apps.churches.services import change_church_status
from apps.members import services
from apps.members.models import MembershipStatus
from apps.permissions.models import Role
from apps.permissions.services import assign_role, remove_role

from .helpers import (
    PASSWORD,
    make_admin,
    make_approved_member,
    make_church,
    make_member,
    make_superuser,
    make_user,
)


class AuditTrailTests(TestCase):
    def setUp(self):
        self.church = make_church()
        self.pastor = make_admin(self.church, "pastor")

    def assertLogged(self, action, **expected):
        entries = AuditLog.objects.filter(action=action)
        self.assertEqual(entries.count(), 1, f"expected exactly one {action} record")
        entry = entries.get()
        for field, value in expected.items():
            self.assertEqual(getattr(entry, field), value, field)
        return entry

    def test_registration_is_logged_without_secrets(self):
        member = services.register_new_member(
            church=self.church, username="newbie", password=PASSWORD, email="n@example.com"
        )
        entry = self.assertLogged(AuditAction.USER_REGISTERED, actor=member.user, church=self.church)
        self.assertEqual(entry.target_id, str(member.user.pk))
        self.assertLogged(AuditAction.MEMBERSHIP_REQUESTED, church=self.church)
        dump = json.dumps(list(AuditLog.objects.values("metadata", "action", "actor_username")), default=str)
        self.assertNotIn(PASSWORD, dump)
        self.assertNotIn("n@example.com", dump)

    def test_membership_decisions_are_logged(self):
        to_approve = make_member(self.church, make_user("a"), MembershipStatus.PENDING)
        to_reject = make_member(self.church, make_user("b"), MembershipStatus.PENDING)
        services.approve_member(actor=self.pastor, member=to_approve)
        self.assertLogged(
            AuditAction.MEMBERSHIP_APPROVED,
            actor=self.pastor,
            church=self.church,
            target_id=str(to_approve.pk),
        )
        services.reject_member(actor=self.pastor, member=to_reject, reason="No")
        self.assertLogged(AuditAction.MEMBERSHIP_REJECTED, actor=self.pastor, target_id=str(to_reject.pk))
        services.suspend_member(actor=self.pastor, member=to_approve, reason="Review")
        self.assertLogged(AuditAction.MEMBERSHIP_SUSPENDED, target_id=str(to_approve.pk))
        services.reinstate_member(actor=self.pastor, member=to_approve)
        self.assertLogged(AuditAction.MEMBERSHIP_REINSTATED, target_id=str(to_approve.pk))

    def test_failed_authorisation_writes_no_success_record(self):
        member = make_member(self.church, make_user("a"), MembershipStatus.PENDING)
        outsider = make_approved_member(self.church, "plain")
        with self.assertRaises(Exception):
            services.approve_member(actor=outsider, member=member)
        self.assertFalse(AuditLog.objects.filter(action=AuditAction.MEMBERSHIP_APPROVED).exists())

    def test_role_changes_are_logged(self):
        target = make_approved_member(self.church, "target")
        role = Role.objects.get(code="finance_officer")
        assignment = assign_role(actor=self.pastor, church=self.church, user=target, role=role)
        self.assertLogged(AuditAction.ROLE_ASSIGNED, actor=self.pastor, church=self.church)
        remove_role(actor=self.pastor, assignment=assignment)
        entry = self.assertLogged(AuditAction.ROLE_REMOVED, actor=self.pastor, church=self.church)
        self.assertEqual(entry.metadata["role"], "finance_officer")

    def test_church_status_changes_are_logged(self):
        root = make_superuser()
        change_church_status(actor=root, church=self.church, new_status="suspended")
        self.assertLogged(AuditAction.CHURCH_SUSPENDED, actor=root, church=self.church)
        change_church_status(actor=root, church=self.church, new_status="active")
        self.assertLogged(AuditAction.CHURCH_ACTIVATED, actor=root, church=self.church)

    def test_profile_changes_are_logged(self):
        self.client.force_login(self.pastor)
        self.client.post(
            reverse("churches:profile", kwargs={"church_slug": self.church.slug}),
            {"name": "Renamed Chapel"},
        )
        entry = self.assertLogged(AuditAction.CHURCH_UPDATED, actor=self.pastor, church=self.church)
        self.assertEqual(entry.metadata["fields"], ["name"])

    def test_login_events(self):
        make_user("sam")
        self.client.post(reverse("accounts:login"), {"username": "sam", "password": PASSWORD})
        self.assertLogged(AuditAction.USER_LOGIN, actor_username="sam")
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": "sam", "password": "wrong"})
        entry = self.assertLogged(AuditAction.USER_LOGIN_FAILED)
        self.assertEqual(entry.metadata, {"known_account": True})

    def test_failed_login_does_not_store_what_was_typed(self):
        self.client.post(reverse("accounts:login"), {"username": "hunter2-secret", "password": "x"})
        entry = AuditLog.objects.get(action=AuditAction.USER_LOGIN_FAILED)
        self.assertEqual(entry.metadata, {"known_account": False})
        self.assertNotIn("hunter2-secret", json.dumps(entry.metadata))

    def test_metadata_is_sanitised(self):
        entry = record(
            AuditAction.CHURCH_UPDATED,
            church=self.church,
            metadata={
                "password": "x",
                "Password2": "x",
                "auth_token": "t",
                "email": "e@example.com",
                "keep": 1,
                "nested": {"secret_key": "s", "ok": "yes"},
            },
        )
        self.assertEqual(entry.metadata, {"keep": 1, "nested": {"ok": "yes"}})


class AuditImmutabilityTests(TestCase):
    def setUp(self):
        self.entry = record(AuditAction.USER_LOGIN, church=make_church())

    def test_existing_records_cannot_be_modified(self):
        self.entry.action = AuditAction.USER_REGISTERED
        with self.assertRaises(ImmutableAuditError):
            self.entry.save()
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.action, AuditAction.USER_LOGIN)

    def test_records_cannot_be_deleted(self):
        with self.assertRaises(ImmutableAuditError):
            self.entry.delete()
        with self.assertRaises(ImmutableAuditError):
            AuditLog.objects.all().delete()
        with self.assertRaises(ImmutableAuditError):
            AuditLog.objects.filter(pk=self.entry.pk).delete()
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_bulk_update_is_blocked(self):
        with self.assertRaises(ImmutableAuditError):
            AuditLog.objects.update(action=AuditAction.USER_REGISTERED)
        with self.assertRaises(ImmutableAuditError):
            AuditLog.objects.bulk_update([self.entry], ["action"])

    def test_audit_log_is_not_exposed_in_the_django_admin(self):
        self.assertNotIn(AuditLog, admin.site._registry)

    def test_ordinary_users_have_no_http_route_to_audit_data(self):
        church = make_church("Another")
        user = make_approved_member(church, "plain")
        self.client.force_login(user)
        for path in ("/audit/", "/platform-admin/audit/auditlog/", "/api/v1/audit/"):
            with self.subTest(path=path):
                self.assertIn(self.client.get(path).status_code, (302, 403, 404))
