from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.churches.models import ChurchStatus
from apps.members import services
from apps.members.models import Member, MembershipStatus

from .helpers import (
    church_url,
    make_admin,
    make_approved_member,
    make_church,
    make_member,
    make_user,
)


class MembershipWorkflowTests(TestCase):
    def setUp(self):
        self.church = make_church()
        self.pastor = make_admin(self.church, "pastor")

    def _pending(self, username):
        user = make_user(username)
        return make_member(self.church, user, MembershipStatus.PENDING)

    def test_new_membership_is_pending_with_no_approval_data(self):
        member = services.register_new_member(
            church=self.church, username="newbie", password="Tr1al-Hymn-Praise-2026"
        )
        self.assertEqual(member.status, MembershipStatus.PENDING)
        self.assertIsNone(member.approved_by)
        self.assertIsNone(member.approved_at)
        self.assertIsNone(member.member_number)

    def test_registration_refused_for_inactive_church(self):
        church = make_church("Dormant", ChurchStatus.SUSPENDED)
        with self.assertRaises(ValidationError):
            services.register_new_member(
                church=church, username="x", password="Tr1al-Hymn-Praise-2026"
            )

    def test_non_approved_members_cannot_enter_member_pages(self):
        home = church_url("members:home", self.church)
        status_page = church_url("members:status", self.church)
        for status in (
            MembershipStatus.PENDING,
            MembershipStatus.REJECTED,
            MembershipStatus.SUSPENDED,
            MembershipStatus.DEACTIVATED,
        ):
            with self.subTest(status=status):
                user = make_user(f"user_{status}")
                make_member(self.church, user, status)
                self.client.force_login(user)
                self.assertRedirects(self.client.get(home), status_page)

    def test_approved_member_can_access_member_pages(self):
        user = make_approved_member(self.church, "approved")
        self.client.force_login(user)
        response = self.client.get(church_url("members:home", self.church))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.church.name)

    def test_approved_member_loses_access_when_church_suspended(self):
        user = make_approved_member(self.church, "approved")
        self.church.status = ChurchStatus.SUSPENDED
        self.church.save()
        self.client.force_login(user)
        response = self.client.get(church_url("members:home", self.church))
        self.assertRedirects(response, church_url("members:status", self.church))

    def test_user_without_membership_gets_403(self):
        self.client.force_login(make_user("stranger"))
        self.assertEqual(self.client.get(church_url("members:home", self.church)).status_code, 403)

    def test_admin_approves_member_and_approval_is_recorded(self):
        member = self._pending("applicant")
        self.client.force_login(self.pastor)
        response = self.client.post(
            church_url("members:action", self.church, pk=member.pk, action="approve")
        )
        self.assertEqual(response.status_code, 302)
        member.refresh_from_db()
        self.assertEqual(member.status, MembershipStatus.APPROVED)
        self.assertEqual(member.approved_by, self.pastor)
        self.assertIsNotNone(member.approved_at)
        self.assertEqual(member.member_number, "00001")

    def test_member_numbers_are_sequential_and_unique_per_church(self):
        first, second = self._pending("a1"), self._pending("a2")
        services.approve_member(actor=self.pastor, member=first)
        services.approve_member(actor=self.pastor, member=second)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.member_number, second.member_number), ("00001", "00002"))

    def test_same_member_number_allowed_in_different_churches(self):
        other = make_church("Other Church")
        admin_b = make_admin(other, "pastor_b")
        member_a = self._pending("ma")
        member_b = make_member(other, make_user("mb"), MembershipStatus.PENDING)
        services.approve_member(actor=self.pastor, member=member_a)
        services.approve_member(actor=admin_b, member=member_b)
        member_a.refresh_from_db()
        member_b.refresh_from_db()
        self.assertEqual(member_a.member_number, member_b.member_number)

    def test_only_authorised_users_can_approve(self):
        member = self._pending("applicant")
        url = church_url("members:action", self.church, pk=member.pk, action="approve")
        ordinary = make_approved_member(self.church, "ordinary")
        finance = make_admin(self.church, "finance", role="finance_officer")
        for user in (ordinary, finance):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.post(url).status_code, 403)
        member.refresh_from_db()
        self.assertEqual(member.status, MembershipStatus.PENDING)

    def test_approve_requires_post(self):
        member = self._pending("applicant")
        self.client.force_login(self.pastor)
        url = church_url("members:action", self.church, pk=member.pk, action="approve")
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_reject_and_suspend_require_a_reason(self):
        pending = self._pending("p1")
        with self.assertRaises(ValidationError):
            services.reject_member(actor=self.pastor, member=pending, reason="  ")
        services.reject_member(actor=self.pastor, member=pending, reason="Not a resident")
        pending.refresh_from_db()
        self.assertEqual(pending.status, MembershipStatus.REJECTED)
        self.assertEqual(pending.status_reason, "Not a resident")

        approved = make_member(self.church, make_user("p2"))
        with self.assertRaises(ValidationError):
            services.suspend_member(actor=self.pastor, member=approved, reason="")
        services.suspend_member(actor=self.pastor, member=approved, reason="Misconduct")
        approved.refresh_from_db()
        self.assertEqual(approved.status, MembershipStatus.SUSPENDED)

    def test_suspended_member_loses_access_and_can_be_reinstated(self):
        member = make_member(self.church, make_user("s1"))
        services.suspend_member(actor=self.pastor, member=member, reason="Review")
        self.client.force_login(member.user)
        home = church_url("members:home", self.church)
        self.assertRedirects(self.client.get(home), church_url("members:status", self.church))
        services.reinstate_member(actor=self.pastor, member=member)
        self.assertEqual(self.client.get(home).status_code, 200)

    def test_invalid_transitions_are_refused(self):
        approved = make_member(self.church, make_user("t1"))
        with self.assertRaises(ValidationError):
            services.approve_member(actor=self.pastor, member=approved)  # already approved
        with self.assertRaises(ValidationError):
            services.reinstate_member(actor=self.pastor, member=approved)  # not suspended

    def test_admin_cannot_change_their_own_membership(self):
        own = Member.objects.get(user=self.pastor)
        with self.assertRaises(ValidationError):
            services.suspend_member(actor=self.pastor, member=own, reason="x")

    def test_service_rejects_unauthorised_actor(self):
        member = self._pending("applicant")
        with self.assertRaises(PermissionDenied):
            services.approve_member(actor=make_approved_member(self.church, "nobody"), member=member)


class MembershipConstraintTests(TestCase):
    """The same rules must hold at the database level, not only in services."""

    def setUp(self):
        self.church = make_church()

    def test_approved_member_requires_approver_and_timestamp(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Member.objects.create(
                church=self.church, user=make_user("u1"), status=MembershipStatus.APPROVED
            )

    def test_rejected_and_suspended_require_reason(self):
        for status in (MembershipStatus.REJECTED, MembershipStatus.SUSPENDED):
            with self.subTest(status=status):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Member.objects.create(
                        church=self.church, user=make_user(f"r_{status}"), status=status
                    )

    def test_member_number_unique_within_church(self):
        first = make_member(self.church, make_user("n1"))
        second = make_member(self.church, make_user("n2"))
        Member.objects.filter(pk=first.pk).update(member_number="00001")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Member.objects.filter(pk=second.pk).update(member_number="00001")

    def test_one_membership_per_user_per_church_but_many_churches_allowed(self):
        user = make_user("multi")
        make_member(self.church, user, MembershipStatus.PENDING)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Member.objects.create(church=self.church, user=user)
        other = make_church("Second Church")
        Member.objects.create(church=other, user=user)  # allowed
        self.assertEqual(user.memberships.count(), 2)

    def test_model_clean_validates_rules(self):
        member = Member(church=self.church, user=make_user("c1"), status=MembershipStatus.REJECTED)
        with self.assertRaises(ValidationError):
            member.full_clean()
