from django.contrib import messages
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.views.generic import TemplateView, UpdateView

from apps.permissions.mixins import ChurchPermissionRequiredMixin

from .forms import ChurchProfileForm
from .services import update_church_profile


class ChurchAdminHomeView(ChurchPermissionRequiredMixin, TemplateView):
    """Basic church administration hub: links to what the user is allowed to manage."""

    required_any = ("membership.view", "church.manage", "roles.assign", "audit.view")
    template_name = "churches/admin_home.html"


class ChurchProfileView(ChurchPermissionRequiredMixin, UpdateView):
    required_permission = "church.manage"
    form_class = ChurchProfileForm
    template_name = "churches/profile_form.html"

    def get_object(self, queryset=None):
        # Always the church from the URL (already authorised), never an id from the request.
        return self.church

    def form_valid(self, form):
        self.object = update_church_profile(actor=self.request.user, form=form, request=self.request)
        messages.success(self.request, "Church profile updated.")
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        return reverse("churches:profile", kwargs={"church_slug": self.church.slug})
