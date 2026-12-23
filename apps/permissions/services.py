"""Role assignment and support-access services.

Business rules:
  * Only holders of `roles.assign` in THAT church can assign/remove roles.
  * No privilege escalation: you can only assign/remove a role whose permissions
    are a subset of your own in that church.
  * Roles can only go to users with an approved membership in that church.
  * You cannot remove your own role (prevents accidental lock-out).
"""
from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditAction
from apps.audit.services import record

from .checks import has_approved_membership, user_permission_codenames
from .models import ChurchRoleAssignment, SupportAccessGrant
from .registry import MAX_SUPPORT_ACCESS_HOURS


def _role_codenames(role):
    return set(role.permissions.values_list("codename", flat=True))


def _require_assigner(actor, church, role):
    actor_codes = user_permission_codenames(actor, church)
    if "roles.assign" not in actor_codes:
        raise PermissionDenied("You may not manage roles in this church.")
    if not _role_codenames(role) <= actor_codes:
        raise PermissionDenied("You cannot manage a role with permissions you do not hold.")


@transaction.atomic
def assign_role(*, actor, church, user, role, request=None):
    _require_assigner(actor, church, role)
    if not has_approved_membership(user, church):
        raise ValidationError("Roles can only be given to approved members of this church.")
    assignment, created = ChurchRoleAssignment.objects.get_or_create(
        church=church, user=user, role=role, defaults={"assigned_by": actor}
    )
    if not created:
        raise ValidationError("That member already has this role.")
    record(
        AuditAction.ROLE_ASSIGNED,
        actor=actor,
        church=church,
        target=assignment,
        metadata={"role": role.code, "assigned_user_id": user.pk},
        request=request,
    )
    return assignment


@transaction.atomic
def remove_role(*, actor, assignment, request=None):
    locked = (
        ChurchRoleAssignment.objects.select_for_update(of=("self",))
        .select_related("role", "church")
        .get(pk=assignment.pk)
    )
    _require_assigner(actor, locked.church, locked.role)
    if locked.user_id == actor.pk:
        raise ValidationError("You cannot remove your own role.")
    record(
        AuditAction.ROLE_REMOVED,
        actor=actor,
        church=locked.church,
        target=locked,
        metadata={"role": locked.role.code, "removed_user_id": locked.user_id},
        request=request,
    )
    locked.delete()


@transaction.atomic
def grant_support_access(*, actor, church, grantee, reason, hours, request=None):
    """A church authority lets a platform admin view this church for a limited time."""
    if "church.manage" not in user_permission_codenames(actor, church):
        raise PermissionDenied("Only a church administrator can authorise support access.")
    if not (grantee.is_active and grantee.is_superuser):
        raise ValidationError("Support access can only be granted to platform administrators.")
    if not reason or not reason.strip():
        raise ValidationError("A reason is required.")
    hours = int(hours)
    if not 1 <= hours <= MAX_SUPPORT_ACCESS_HOURS:
        raise ValidationError(f"Duration must be between 1 and {MAX_SUPPORT_ACCESS_HOURS} hours.")
    now = timezone.now()
    grant = SupportAccessGrant.objects.create(
        church=church,
        grantee=grantee,
        granted_by=actor,
        reason=reason.strip(),
        created_at=now,
        expires_at=now + timedelta(hours=hours),
    )
    record(
        AuditAction.SUPPORT_ACCESS_GRANTED,
        actor=actor,
        church=church,
        target=grant,
        metadata={"grantee_id": grantee.pk, "hours": hours, "reason": grant.reason},
        request=request,
    )
    return grant


@transaction.atomic
def revoke_support_access(*, actor, grant, request=None):
    locked = SupportAccessGrant.objects.select_for_update(of=("self",)).select_related("church").get(
        pk=grant.pk
    )
    if "church.manage" not in user_permission_codenames(actor, locked.church):
        raise PermissionDenied("Only a church administrator can revoke support access.")
    if locked.revoked_at is not None:
        raise ValidationError("This grant has already been revoked.")
    locked.revoked_at = timezone.now()
    locked.save(update_fields=["revoked_at"])
    record(
        AuditAction.SUPPORT_ACCESS_REVOKED,
        actor=actor,
        church=locked.church,
        target=locked,
        metadata={"grantee_id": locked.grantee_id},
        request=request,
    )
