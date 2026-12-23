"""Platform (Super Administrator) pages.

These show church METADATA and let platform admins change a church's status. They
intentionally expose no members, roles, audit data or financial records.
"""
from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import ListView

from .models import Church
from .services import change_church_status


class PlatformAdminRequiredMixin(UserPassesTestMixin):
    def test_func(self):
        user = self.request.user
        return user.is_authenticated and user.is_active and user.is_superuser


class PlatformChurchListView(PlatformAdminRequiredMixin, ListView):
    model = Church
    template_name = "churches/platform_churches.html"
    context_object_name = "churches"


class PlatformChurchStatusView(PlatformAdminRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        church = get_object_or_404(Church, pk=pk)
        try:
            change_church_status(
                actor=request.user,
                church=church,
                new_status=request.POST.get("status", ""),
                request=request,
            )
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"{church.name} updated.")
        return redirect("platform:churches")
