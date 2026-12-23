from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.churches.models import ChurchStatus
from apps.churches.scoping import ensure_same_church
from apps.members import services
from apps.members.models import Member, MembershipStatus
from apps.permissions.forms import AssignRoleForm
from apps.permissions.models import ChurchRoleAssignment, Role
from apps.permissions.services import assign_role

from .helpers import (
    church_url,
    give_role,
    make_admin,
    make_approved_member,
    make_church,
    make_member,
    make_user,
)


class TenantIsolationTests(TestCase):
    def setUp(self):
        self.church_a = make_church("Church A")
        self.church_b = make_church("Church B")
        self.admin_a = make_admin(self.church_a, "admin_a")
        self.admin_b = make_admin(self.church_b, "admin_b")
        self.member_a = make_approved_member(self.church_a, "member_a")
        self.pending_b = make_member(self.church_b, make_user("pending_b"), MembershipStatus.PENDING)

    def api_url(self, church):
        return reverse("api_church_members", kwargs={"church_slug": church.slug})

    # --- reads -----------------------------------------------------------
    def test_scoped_queryset_returns_only_one_church(self):
        usernames = set(Member.objects.for_church(self.church_a).values_list("user__username", flat=True))
        self.assertEqual(usernames, {"admin_a", "member_a"})

    def test_scoped_queryset_requires_a_church(self):
        with self.assertRaises(ValueError):
            Member.objects.for_church(None)

    def test_church_a_admin_cannot_retrieve_church_b_members_via_api(self):
        self.client.force_login(self.admin_a)
        self.assertEqual(self.client.get(self.api_url(self.church_b)).status_code, 403)

    def test_api_lists_only_own_church_members(self):
        self.client.force_login(self.admin_a)
        response = self.client.get(self.api_url(self.church_a))
        self.assertEqual(response.status_code, 200)
        usernames = {row["username"] for row in response.json()["results"]}
        self.assertEqual(usernames, {"admin_a", "member_a"})
        self.assertNotIn("email", response.json()["results"][0])

    def test_api_requires_authentication_and_permission(self):
        self.assertIn(self.client.get(self.api_url(self.church_a)).status_code, (401, 403))
        self.client.force_login(self.member_a)  # approved but no membership.view
        self.assertEqual(self.client.get(self.api_url(self.church_a)).status_code, 403)

    def test_api_unknown_church_is_404(self):
        self.client.force_login(self.admin_a)
        response = self.client.get(reverse("api_church_members", kwargs={"church_slug": "nope"}))
        self.assertEqual(response.status_code, 404)

    def test_church_b_members_never_appear_on_church_a_member_page(self):
        self.client.force_login(self.admin_a)
        response = self.client.get(church_url("members:list", self.church_a))
        self.assertContains(response, "member_a")
        self.assertNotContains(response, "pending_b")

    def test_cross_church_page_access_is_denied(self):
        self.client.force_login(self.admin_a)
        for name in ("members:list", "permissions:roles", "churches:profile", "members:home"):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(church_url(name, self.church_b)).status_code, 403)

    # --- writes ----------------------------------------------------------
    def test_admin_a_cannot_approve_church_b_member_via_church_b_url(self):
        self.client.force_login(self.admin_a)
        url = church_url("members:action", self.church_b, pk=self.pending_b.pk, action="approve")
        self.assertEqual(self.client.post(url).status_code, 403)
        self.pending_b.refresh_from_db()
        self.assertEqual(self.pending_b.status, MembershipStatus.PENDING)

    def test_admin_a_cannot_approve_church_b_member_via_church_a_url(self):
        # Church-id manipulation: own church in the URL, foreign member id.
        self.client.force_login(self.admin_a)
        url = church_url("members:action", self.church_a, pk=self.pending_b.pk, action="approve")
        self.assertEqual(self.client.post(url).status_code, 404)
        self.pending_b.refresh_from_db()
        self.assertEqual(self.pending_b.status, MembershipStatus.PENDING)

    def test_services_reject_cross_church_actions(self):
        with self.assertRaises(PermissionDenied):
            services.approve_member(actor=self.admin_a, member=self.pending_b)
        with self.assertRaises(PermissionDenied):
            services.reject_member(actor=self.admin_a, member=self.pending_b, reason="x")

    def test_ensure_same_church_guard(self):
        member_b = Member.objects.get(user=self.admin_b)
        with self.assertRaises(PermissionDenied):
            ensure_same_church(member_b, self.church_a)
        ensure_same_church(member_b, self.church_b)  # no error

    def test_profile_update_cannot_alter_protected_fields_or_other_churches(self):
        self.client.force_login(self.admin_a)
        response = self.client.post(
            church_url("churches:profile", self.church_a),
            {
                "name": "Church A Renamed",
                "status": "suspended",  # mass-assignment attempt
                "slug": "hijacked",
                "registration_number": "FAKE-1",
                "id": str(self.church_b.pk),
                "member_counter": "999",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.church_a.refresh_from_db()
        self.church_b.refresh_from_db()
        self.assertEqual(self.church_a.name, "Church A Renamed")
        self.assertEqual(self.church_a.status, ChurchStatus.ACTIVE)
        self.assertEqual(self.church_a.slug, "church-a")
        self.assertEqual(self.church_a.registration_number, "")
        self.assertEqual(self.church_a.member_counter, 0)
        self.assertEqual(self.church_b.name, "Church B")

    def test_member_cannot_change_church_by_manipulating_request(self):
        self.client.force_login(self.member_a)
        # Query/POST parameters naming another church are ignored; the URL decides.
        response = self.client.get(
            church_url("members:home", self.church_a), {"church": str(self.church_b.pk)}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["church"], self.church_a)
        # And the other church's pages stay closed.
        self.assertEqual(self.client.get(church_url("members:home", self.church_b)).status_code, 403)
        self.client.post(church_url("members:home", self.church_a), {"church": str(self.church_b.pk)})
        self.assertFalse(Member.objects.filter(user=self.member_a, church=self.church_b).exists())

    def test_role_assignment_form_only_offers_members_of_this_church(self):
        form = AssignRoleForm(church=self.church_a)
        offered = set(form.fields["user"].queryset.values_list("username", flat=True))
        self.assertEqual(offered, {"admin_a", "member_a"})

    def test_role_cannot_be_assigned_to_a_user_of_another_church(self):
        role = Role.objects.get(code="finance_officer")
        with self.assertRaises(ValidationError):
            assign_role(actor=self.admin_a, church=self.church_a, user=self.admin_b, role=role)
        self.client.force_login(self.admin_a)
        response = self.client.post(
            church_url("permissions:roles", self.church_a),
            {"user": str(self.admin_b.pk), "role": role.pk},
        )
        self.assertEqual(response.status_code, 200)  # form re-rendered with an error
        self.assertFalse(
            ChurchRoleAssignment.objects.filter(church=self.church_a, user=self.admin_b).exists()
        )

    def test_role_removal_is_church_scoped(self):
        assignment_b = ChurchRoleAssignment.objects.get(church=self.church_b, user=self.admin_b)
        self.client.force_login(self.admin_a)
        via_b = church_url("permissions:role_remove", self.church_b, pk=assignment_b.pk)
        via_a = church_url("permissions:role_remove", self.church_a, pk=assignment_b.pk)
        self.assertEqual(self.client.post(via_b).status_code, 403)
        self.assertEqual(self.client.post(via_a).status_code, 404)
        self.assertTrue(ChurchRoleAssignment.objects.filter(pk=assignment_b.pk).exists())

    def test_roles_do_not_leak_across_churches_for_the_same_user(self):
        user = make_user("both")
        make_member(self.church_a, user)
        make_member(self.church_b, user)
        give_role(self.church_a, user, "it_admin")
        self.client.force_login(user)
        self.assertEqual(self.client.get(church_url("members:list", self.church_a)).status_code, 200)
        self.assertEqual(self.client.get(church_url("members:list", self.church_b)).status_code, 403)

    def test_user_may_have_pending_membership_in_second_church(self):
        user = make_approved_member(self.church_a, "joiner")
        make_member(self.church_b, user, MembershipStatus.PENDING)
        self.client.force_login(user)
        self.assertEqual(self.client.get(church_url("members:home", self.church_a)).status_code, 200)
        self.assertRedirects(
            self.client.get(church_url("members:home", self.church_b)),
            church_url("members:status", self.church_b),
        )

    def test_status_page_only_shows_own_membership(self):
        self.client.force_login(self.member_a)
        self.assertEqual(self.client.get(church_url("members:status", self.church_b)).status_code, 403)
