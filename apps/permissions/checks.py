"""Backend permission checks. Every sensitive action must go through these.

Rules:
  * Church permissions come ONLY from role assignments in that church, and only
    while the user holds an APPROVED membership there and the church is ACTIVE.
  * A platform superuser gets NO church permissions from being a superuser.
  * The one exception is an explicit, unexpired, unrevoked SupportAccessGrant,
    which yields the read-only SUPPORT_ACCESS_PERMISSIONS for that church.
"""
from django.utils import timezone

from apps.churches.models import ChurchStatus
from apps.members.models import Member, MembershipStatus

from .models import Permission, SupportAccessGrant
from .registry import SUPPORT_ACCESS_PERMISSIONS


def get_active_support_grant(user, church):
    if not (user and user.is_authenticated and user.is_active and user.is_superuser):
        return None
    return (
        SupportAccessGrant.objects.for_church(church)
        .filter(grantee=user, revoked_at__isnull=True, expires_at__gt=timezone.now())
        .first()
    )


def has_approved_membership(user, church):
    return Member.objects.for_church(church).filter(
        user=user, status=MembershipStatus.APPROVED
    ).exists()


def user_permission_codenames(user, church):
    """All permission codenames `user` holds in `church`, as a frozenset."""
    if not (user and user.is_authenticated and user.is_active):
        return frozenset()
    codes = set()
    if church.status == ChurchStatus.ACTIVE and has_approved_membership(user, church):
        codes.update(
            Permission.objects.filter(
                roles__assignments__church=church, roles__assignments__user=user
            ).values_list("codename", flat=True)
        )
    if get_active_support_grant(user, church) is not None:
        codes.update(SUPPORT_ACCESS_PERMISSIONS)
    return frozenset(codes)


def has_church_permission(user, church, codename):
    return codename in user_permission_codenames(user, church)
