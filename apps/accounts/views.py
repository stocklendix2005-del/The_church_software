from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.db import IntegrityError
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import FormView

from apps.members.services import register_new_member

from .forms import LoginForm, RegistrationForm, TCSPasswordResetForm, TCSSetPasswordForm


class TCSLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class TCSLogoutView(LogoutView):
    """POST only (Django 5). Redirects to LOGOUT_REDIRECT_URL."""


class RegisterView(FormView):
    template_name = "accounts/register.html"
    form_class = RegistrationForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("landing")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            member = register_new_member(
                church=data["church"],
                username=data["username"],
                password=data["password1"],
                first_name=data["first_name"],
                last_name=data["last_name"],
                email=data["email"],
                phone_number=data["phone_number"],
                request=self.request,
            )
        except IntegrityError:
            # Lost a race on the username unique constraint.
            form.add_error("username", "That username is no longer available.")
            return self.form_invalid(form)
        login(self.request, member.user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(
            self.request,
            "Your account is created. A church administrator must approve your membership.",
        )
        return redirect("members:status", church_slug=member.church.slug)


class TCSPasswordResetView(PasswordResetView):
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    form_class = TCSPasswordResetForm
    success_url = reverse_lazy("accounts:password_reset_done")


class TCSPasswordResetDoneView(PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


class TCSPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    form_class = TCSSetPasswordForm
    success_url = reverse_lazy("accounts:password_reset_complete")


class TCSPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"
