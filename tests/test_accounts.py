import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from apps.audit.models import AuditAction, AuditLog
from apps.churches.models import ChurchStatus
from apps.members.models import Member, MembershipStatus

from .helpers import PASSWORD, church_url, make_church, make_member, make_user

User = get_user_model()


class RegistrationTests(TestCase):
    def setUp(self):
        self.church = make_church()
        self.url = reverse("accounts:register")

    def payload(self, **overrides):
        data = {
            "church": str(self.church.pk),
            "first_name": "Ada",
            "last_name": "Njeri",
            "username": "ada",
            "email": "ada@example.com",
            "phone_number": "+254700000000",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return data

    def test_successful_registration_creates_user_and_pending_membership(self):
        response = self.client.post(self.url, self.payload())
        self.assertRedirects(response, church_url("members:status", self.church))
        user = User.objects.get(username="ada")
        self.assertNotEqual(user.password, PASSWORD)  # hashed, never plain text
        self.assertTrue(user.check_password(PASSWORD))
        member = Member.objects.get(user=user)
        self.assertEqual(member.church, self.church)
        self.assertEqual(member.status, MembershipStatus.PENDING)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.USER_REGISTERED).exists())

    def test_invalid_registrations_are_rejected(self):
        make_user("Taken")
        pending_church = make_church("Other", status=ChurchStatus.PENDING)
        cases = {
            "password mismatch": ({"password2": "different"}, "password2"),
            "weak password": ({"password1": "password", "password2": "password"}, "password1"),
            "duplicate username (case-insensitive)": ({"username": "taken"}, "username"),
            "church not active": ({"church": str(pending_church.pk)}, "church"),
            "missing email": ({"email": ""}, "email"),
            "bad phone": ({"phone_number": "abc"}, "phone_number"),
        }
        for label, (overrides, field) in cases.items():
            with self.subTest(label):
                response = self.client.post(self.url, self.payload(**overrides))
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
        self.assertFalse(User.objects.filter(username="ada").exists())
        self.assertEqual(Member.objects.count(), 0)

    def test_email_and_phone_are_not_unique(self):
        make_user("first")
        response = self.client.post(
            self.url, self.payload(email="first@example.com", username="second")
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username="second").exists())


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.church = make_church()
        self.user = make_user("sam")
        make_member(self.church, self.user)

    def test_successful_login(self):
        response = self.client.post(
            reverse("accounts:login"), {"username": "sam", "password": PASSWORD}
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertTrue(AuditLog.objects.filter(action=AuditAction.USER_LOGIN).exists())

    def test_invalid_login(self):
        response = self.client.post(
            reverse("accounts:login"), {"username": "sam", "password": "wrong"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_account_cannot_log_in(self):
        self.user.is_active = False
        self.user.save()
        response = self.client.post(
            reverse("accounts:login"), {"username": "sam", "password": PASSWORD}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post_and_ends_session(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_private_route_requires_authentication(self):
        response = self.client.get(reverse("landing"))
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={reverse('landing')}"
        )


class PasswordResetTests(TestCase):
    NEW_PASSWORD = "N3w-Anthem-Passphrase-99"

    def setUp(self):
        self.user = make_user("amy")

    def test_full_reset_workflow(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "amy@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        link = re.search(r"https?://[^/\s]+(/\S+)", mail.outbox[0].body).group(1)
        response = self.client.get(link, follow=True)
        self.assertEqual(response.status_code, 200)
        set_password_url = response.redirect_chain[-1][0]

        response = self.client.post(
            set_password_url,
            {"new_password1": self.NEW_PASSWORD, "new_password2": self.NEW_PASSWORD},
        )
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.assertTrue(self.client.login(username="amy", password=self.NEW_PASSWORD))

    def test_old_password_stops_working(self):
        self.client.post(reverse("accounts:password_reset"), {"email": "amy@example.com"})
        link = re.search(r"https?://[^/\s]+(/\S+)", mail.outbox[0].body).group(1)
        response = self.client.get(link, follow=True)
        self.client.post(
            response.redirect_chain[-1][0],
            {"new_password1": self.NEW_PASSWORD, "new_password2": self.NEW_PASSWORD},
        )
        self.client.logout()
        self.assertFalse(self.client.login(username="amy", password=PASSWORD))

    def test_unknown_email_gives_same_response_and_sends_nothing(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "nobody@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_token_is_rejected(self):
        response = self.client.get(
            reverse("accounts:password_reset_confirm", kwargs={"uidb64": "abc", "token": "bad-token"})
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["validlink"])
