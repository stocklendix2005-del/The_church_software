from django import forms
from django.contrib.auth import get_user_model

from apps.accounts.forms import BootstrapFormMixin
from apps.members.models import MembershipStatus

from .models import Role


class _MemberChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, user):
        return f"{user.get_full_name() or user.username} ({user.username})"


class AssignRoleForm(BootstrapFormMixin, forms.Form):
    """The user choices are limited to approved members of THIS church, so a user id
    from another church simply fails validation ("Select a valid choice")."""

    user = _MemberChoiceField(queryset=get_user_model().objects.none(), label="Member")
    role = forms.ModelChoiceField(queryset=Role.objects.all(), label="Role")

    def __init__(self, *args, church, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = (
            get_user_model()
            .objects.filter(
                memberships__church=church, memberships__status=MembershipStatus.APPROVED
            )
            .order_by("first_name", "last_name", "username")
        )
