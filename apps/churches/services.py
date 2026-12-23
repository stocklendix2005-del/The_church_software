from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.audit.models import AuditAction
from apps.audit.services import record

from .models import Church, ChurchStatus

_ACTION_FOR_STATUS = {
    ChurchStatus.ACTIVE: AuditAction.CHURCH_ACTIVATED,
    ChurchStatus.SUSPENDED: AuditAction.CHURCH_SUSPENDED,
    ChurchStatus.DEACTIVATED: AuditAction.CHURCH_DEACTIVATED,
    ChurchStatus.PENDING: AuditAction.CHURCH_STATUS_CHANGED,
}


@transaction.atomic
def change_church_status(*, actor, church, new_status, request=None):
    """Platform-level operation: only a Super Administrator may change a church's status."""
    if not (actor.is_active and actor.is_superuser):
        raise PermissionDenied("Only platform administrators can change a church's status.")
    if new_status not in ChurchStatus.values:
        raise ValidationError("Unknown status.")
    locked = Church.objects.select_for_update().get(pk=church.pk)
    if locked.status == new_status:
        raise ValidationError(f"The church is already {new_status}.")
    old_status = locked.status
    locked.status = new_status
    locked.save(update_fields=["status", "updated_at"])
    record(
        _ACTION_FOR_STATUS[new_status],
        actor=actor,
        church=locked,
        target=locked,
        metadata={"from": old_status, "to": new_status},
        request=request,
    )
    return locked


@transaction.atomic
def update_church_profile(*, actor, form, request=None):
    """Save a validated ChurchProfileForm and audit which fields changed."""
    changed = list(form.changed_data)
    church = form.save()
    record(
        AuditAction.CHURCH_UPDATED,
        actor=actor,
        church=church,
        target=church,
        metadata={"fields": changed},
        request=request,
    )
    return church
