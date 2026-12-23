from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import TemplateView

from .forms import AssignRoleForm
from .mixins import ChurchPermissionRequiredMixin
from .models import ChurchRoleAssignment
from .services import assign_role, remove_role


class RoleAssignmentsView(ChurchPermissionRequiredMixin, TemplateView):
    required_permission = "roles.assign"
    template_name = "permissions/roles.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("form", AssignRoleForm(church=self.church))
        context["assignments"] = ChurchRoleAssignment.objects.for_church(self.church).select_related(
            "user", "role"
        )
        return context

    def post(self, request, *args, **kwargs):
        form = AssignRoleForm(request.POST, church=self.church)
        if form.is_valid():
            try:
                assign_role(
                    actor=request.user,
                    church=self.church,  # from the URL, never from POST data
                    user=form.cleaned_data["user"],
                    role=form.cleaned_data["role"],
                    request=request,
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, "Role assigned.")
                return redirect("permissions:roles", church_slug=self.church.slug)
        context = self.get_context_data(form=form)
        return self.render_to_response(context)


class RoleRemoveView(ChurchPermissionRequiredMixin, View):
    required_permission = "roles.assign"
    http_method_names = ["post"]

    def post(self, request, church_slug, pk):
        assignment = get_object_or_404(ChurchRoleAssignment.objects.for_church(self.church), pk=pk)
        try:
            remove_role(actor=request.user, assignment=assignment, request=request)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, "Role removed.")
        return redirect("permissions:roles", church_slug=self.church.slug)
