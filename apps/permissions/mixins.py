"""View mixins that establish and enforce the church context.

The church is resolved from the URL slug ONLY. Nothing in GET/POST data can change
which church a request acts on, and every user is authorised against that church
before the view body runs.

Responses:
  * unknown church slug                      -> 404
  * authenticated but no standing/permission -> 403
  * member whose status is not approved      -> redirect to the membership status page
  * unauthenticated                          -> redirect to login
"""
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.shortcuts import get_object_or_404, redirect

from apps.audit.models import AuditAction
from apps.audit.services import record
from apps.churches.models import Church, ChurchStatus
from apps.members.models import Member, MembershipStatus

from .checks import get_active_support_grant, has_approved_membership, user_permission_codenames


class ChurchContextMixin(LoginRequiredMixin):
    church_kwarg = "church_slug"
    church = None
    church_perms = frozenset()

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.church = get_object_or_404(Church, slug=kwargs[self.church_kwarg])
            denial = self.authorize(request)
            if denial is not None:
                return denial
        return super().dispatch(request, *args, **kwargs)

    def authorize(self, request):
        """Return None to allow, a response to short-circuit, or raise PermissionDenied."""
        return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(church=self.church, church_perms=self.church_perms)
        return context


class ChurchMemberRequiredMixin(ChurchContextMixin):
    """Member-only pages: requires an APPROVED membership in an ACTIVE church."""

    membership = None

    def authorize(self, request):
        membership = Member.objects.for_church(self.church).filter(user=request.user).first()
        if membership is None:
            raise PermissionDenied("You are not a member of this church.")
        if membership.status != MembershipStatus.APPROVED or self.church.status != ChurchStatus.ACTIVE:
            return redirect("members:status", church_slug=self.church.slug)
        self.membership = membership
        self.church_perms = user_permission_codenames(request.user, self.church)
        return None


class ChurchPermissionRequiredMixin(ChurchContextMixin):
    """Administrative pages. Set `required_permission` and/or `required_any`."""

    required_permission = None
    required_any = ()

    def authorize(self, request):
        if self.required_permission is None and not self.required_any:
            raise ImproperlyConfigured("Set required_permission or required_any (fail closed).")
        codes = user_permission_codenames(request.user, self.church)
        allowed = (self.required_permission is None or self.required_permission in codes) and (
            not self.required_any or any(code in codes for code in self.required_any)
        )
        if not allowed:
            raise PermissionDenied("You do not have permission to do that in this church.")
        self.church_perms = codes
        self._log_support_access_if_used(request)
        return None

    def _log_support_access_if_used(self, request):
        user = request.user
        if has_approved_membership(user, self.church):
            return
        if get_active_support_grant(user, self.church) is not None:
            record(
                AuditAction.SUPPORT_ACCESS_USED,
                actor=user,
                church=self.church,
                target=self.church,
                metadata={"path": request.path, "method": request.method},
                request=request,
            )
