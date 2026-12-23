from django.shortcuts import get_object_or_404
from rest_framework.permissions import BasePermission

from apps.churches.models import Church

from .checks import has_church_permission


class HasChurchPermission(BasePermission):
    """DRF counterpart of ChurchPermissionRequiredMixin.

    The view needs a `church_slug` URL kwarg and a `required_permission` attribute.
    The resolved church is stored on `view.church`.
    """

    def has_permission(self, request, view):
        church = get_object_or_404(Church, slug=view.kwargs["church_slug"])
        view.church = church
        return has_church_permission(request.user, church, view.required_permission)
