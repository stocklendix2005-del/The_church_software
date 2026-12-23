from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import ListView, TemplateView

from apps.churches.models import Church, ChurchStatus
from apps.permissions.mixins import ChurchMemberRequiredMixin, ChurchPermissionRequiredMixin

from . import services
from .models import Member, MembershipStatus


class LandingView(LoginRequiredMixin, TemplateView):
    """Authenticated landing page. Users with one membership are sent straight to it."""

    template_name = "members/landing.html"

    def get(self, request, *args, **kwargs):
        # Scoped by USER (not church): these are the caller's own memberships.
        memberships = list(
            Member.objects.filter(user=request.user).select_related("church").order_by("church__name")
        )
        if len(memberships) == 1:
            membership = memberships[0]
            if membership.is_approved and membership.church.status == ChurchStatus.ACTIVE:
                return redirect("members:home", church_slug=membership.church.slug)
            return redirect("members:status", church_slug=membership.church.slug)
        self.memberships = memberships
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["memberships"] = self.memberships
        return context


class MembershipStatusView(LoginRequiredMixin, TemplateView):
    """Shows the caller's own membership state. Reachable in every status, so pending,
    rejected and suspended members can see why they cannot enter."""

    template_name = "members/membership_status.html"

    def get(self, request, *args, **kwargs):
        self.church = get_object_or_404(Church, slug=kwargs["church_slug"])
        self.membership = Member.objects.for_church(self.church).filter(user=request.user).first()
        if self.membership is None:
            raise PermissionDenied("You have no membership in this church.")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(church=self.church, membership=self.membership)
        return context


class ChurchHomeView(ChurchMemberRequiredMixin, TemplateView):
    """Member-only landing page for one church (placeholder for the Phase 2 dashboard)."""

    template_name = "members/church_home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["membership"] = self.membership
        return context


class MemberListView(ChurchPermissionRequiredMixin, ListView):
    required_permission = "membership.view"
    template_name = "members/member_list.html"
    context_object_name = "members"
    paginate_by = 25

    def get_queryset(self):
        queryset = (
            Member.objects.for_church(self.church)
            .select_related("user", "approved_by")
            .order_by("-registered_at")
        )
        status = self.request.GET.get("status")
        if status in MembershipStatus.values:
            queryset = queryset.filter(status=status)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = MembershipStatus.choices
        context["current_status"] = self.request.GET.get("status", "")
        return context


class MemberActionView(ChurchPermissionRequiredMixin, View):
    """POST-only endpoint for approve / reject / suspend / reinstate."""

    required_permission = "membership.manage"
    http_method_names = ["post"]

    # action -> (service function, needs a reason)
    ACTIONS = {
        "approve": (services.approve_member, False),
        "reject": (services.reject_member, True),
        "suspend": (services.suspend_member, True),
        "reinstate": (services.reinstate_member, False),
    }

    def post(self, request, church_slug, pk, action):
        if action not in self.ACTIONS:
            raise PermissionDenied("Unknown action.")
        # Church-scoped lookup: a member id from another church is a 404, never an action.
        member = get_object_or_404(Member.objects.for_church(self.church), pk=pk)
        service, needs_reason = self.ACTIONS[action]
        kwargs = {"actor": request.user, "member": member, "request": request}
        if needs_reason:
            kwargs["reason"] = request.POST.get("reason", "")[:500]
        try:
            service(**kwargs)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"Member {action} completed.")
        return redirect("members:list", church_slug=self.church.slug)
