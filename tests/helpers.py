"""Shared fixtures. Setup writes to the ORM directly; behaviour under test goes through
the real services and views."""
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.churches.models import Church, ChurchStatus
from apps.members.models import Member, MembershipStatus
from apps.permissions.models import ChurchRoleAssignment, Role

PASSWORD = "Tr1al-Hymn-Praise-2026"


def make_church(name="Grace Chapel", status=ChurchStatus.ACTIVE):
    return Church.objects.create(name=name, status=status)


def make_user(username, **extra):
    return get_user_model().objects.create_user(
        username=username, password=PASSWORD, email=f"{username}@example.com", **extra
    )


def make_superuser(username="root"):
    return get_user_model().objects.create_superuser(
        username=username, password=PASSWORD, email=f"{username}@example.com"
    )


def make_member(church, user, status=MembershipStatus.APPROVED):
    fields = {"church": church, "user": user, "status": status}
    if status == MembershipStatus.APPROVED:
        fields.update(
            approved_by=user, approved_at=timezone.now(), member_number=f"T-{user.username}"[:20]
        )
    if status in (MembershipStatus.REJECTED, MembershipStatus.SUSPENDED):
        fields["status_reason"] = "test reason"
    return Member.objects.create(**fields)


def give_role(church, user, code, assigned_by=None):
    return ChurchRoleAssignment.objects.create(
        church=church, user=user, role=Role.objects.get(code=code), assigned_by=assigned_by or user
    )


def make_admin(church, username, role="pastor"):
    """An approved member holding `role` in `church`."""
    user = make_user(username)
    make_member(church, user)
    give_role(church, user, role)
    return user


def make_approved_member(church, username):
    user = make_user(username)
    make_member(church, user)
    return user


def church_url(name, church, **kwargs):
    return reverse(name, kwargs={"church_slug": church.slug, **kwargs})
