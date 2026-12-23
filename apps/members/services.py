"""Membership business operations. All state changes go through here, never through views.

Workflow:
    register_new_member -> PENDING
    PENDING   --approve_member-->   APPROVED   (records approver + timestamp, issues member number)
    PENDING   --reject_member-->    REJECTED   (reason required)
    APPROVED  --suspend_member-->   SUSPENDED  (reason required)
    SUSPENDED --reinstate_member--> APPROVED

Every operation locks the member row, re-checks the actor's permission IN THAT
CHURCH, and writes an audit record in the same transaction.
"""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditAction
from apps.audit.services import record
from apps.churches.models import Church, ChurchStatus
from apps.permissions.checks import has_church_permission

from .models import Member, MembershipStatus

MANAGE_PERMISSION = "membership.manage"


@transaction.atomic
def register_new_member(
    *, church, username, password, first_name="", last_name="", email="", phone_number="", request=None
):
    """Create a user account and a PENDING membership in one transaction."""
    if church.status != ChurchStatus.ACTIVE:
        raise ValidationError("This church is not accepting registrations.")
    user = get_user_model().objects.create_user(
        username=username,
        password=password,
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone_number=phone_number,
    )
    member = Member.objects.create(church=church, user=user, status=MembershipStatus.PENDING)
    record(
        AuditAction.USER_REGISTERED,
        actor=user,
        church=church,
        target=user,
        metadata={"church_id": church.pk},
        request=request,
    )
    record(
        AuditAction.MEMBERSHIP_REQUESTED,
        actor=user,
        church=church,
        target=member,
        request=request,
    )
    return member


def _lock_and_authorize(actor, member, allowed_from):
    locked = Member.objects.select_for_update(of=("self",)).select_related("church", "user").get(
        pk=member.pk
    )
    if not has_church_permission(actor, locked.church, MANAGE_PERMISSION):
        raise PermissionDenied("You may not manage memberships in this church.")
    if locked.user_id == actor.pk:
        raise ValidationError("You cannot change your own membership status.")
    if locked.church.status != ChurchStatus.ACTIVE:
        raise ValidationError("This church is not active.")
    if locked.status not in allowed_from:
        raise ValidationError(f"This action is not available for a {locked.status} member.")
    return locked


def _require_reason(reason):
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("A reason is required.")
    return reason


def _save(member):
    member.status_changed_at = timezone.now()
    member.full_clean()  # model rules + constraint validation before hitting the database
    member.save()


@transaction.atomic
def approve_member(*, actor, member, request=None):
    locked = _lock_and_authorize(actor, member, {MembershipStatus.PENDING})
    church = Church.objects.select_for_update().get(pk=locked.church_id)
    church.member_counter += 1
    church.save(update_fields=["member_counter", "updated_at"])
    locked.member_number = f"{church.member_counter:05d}"
    locked.status = MembershipStatus.APPROVED
    locked.approved_by = actor
    locked.approved_at = timezone.now()
    locked.status_reason = ""
    _save(locked)
    record(
        AuditAction.MEMBERSHIP_APPROVED,
        actor=actor,
        church=church,
        target=locked,
        metadata={"member_number": locked.member_number},
        request=request,
    )
    return locked


@transaction.atomic
def reject_member(*, actor, member, reason, request=None):
    reason = _require_reason(reason)
    locked = _lock_and_authorize(actor, member, {MembershipStatus.PENDING})
    locked.status = MembershipStatus.REJECTED
    locked.status_reason = reason
    _save(locked)
    record(
        AuditAction.MEMBERSHIP_REJECTED,
        actor=actor,
        church=locked.church,
        target=locked,
        metadata={"reason": reason},
        request=request,
    )
    return locked


@transaction.atomic
def suspend_member(*, actor, member, reason, request=None):
    reason = _require_reason(reason)
    locked = _lock_and_authorize(actor, member, {MembershipStatus.APPROVED})
    locked.status = MembershipStatus.SUSPENDED
    locked.status_reason = reason
    _save(locked)
    record(
        AuditAction.MEMBERSHIP_SUSPENDED,
        actor=actor,
        church=locked.church,
        target=locked,
        metadata={"reason": reason},
        request=request,
    )
    return locked


@transaction.atomic
def reinstate_member(*, actor, member, request=None):
    locked = _lock_and_authorize(actor, member, {MembershipStatus.SUSPENDED})
    locked.status = MembershipStatus.APPROVED
    locked.status_reason = ""
    _save(locked)
    record(
        AuditAction.MEMBERSHIP_REINSTATED,
        actor=actor,
        church=locked.church,
        target=locked,
        request=request,
    )
    return locked
