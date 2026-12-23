import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class AuditAction(models.TextChoices):
    USER_REGISTERED = "user.registered", "User registered"
    USER_LOGIN = "user.login", "User logged in"
    USER_LOGIN_FAILED = "user.login_failed", "Login failed"
    MEMBERSHIP_REQUESTED = "membership.requested", "Membership requested"
    MEMBERSHIP_APPROVED = "membership.approved", "Membership approved"
    MEMBERSHIP_REJECTED = "membership.rejected", "Membership rejected"
    MEMBERSHIP_SUSPENDED = "membership.suspended", "Membership suspended"
    MEMBERSHIP_REINSTATED = "membership.reinstated", "Membership reinstated"
    ROLE_ASSIGNED = "role.assigned", "Role assigned"
    ROLE_REMOVED = "role.removed", "Role removed"
    CHURCH_ACTIVATED = "church.activated", "Church activated"
    CHURCH_SUSPENDED = "church.suspended", "Church suspended"
    CHURCH_DEACTIVATED = "church.deactivated", "Church deactivated"
    CHURCH_STATUS_CHANGED = "church.status_changed", "Church status changed"
    CHURCH_UPDATED = "church.updated", "Church profile updated"
    SUPPORT_ACCESS_GRANTED = "support_access.granted", "Support access granted"
    SUPPORT_ACCESS_REVOKED = "support_access.revoked", "Support access revoked"
    SUPPORT_ACCESS_USED = "support_access.used", "Support access used"


class ImmutableAuditError(Exception):
    """Raised on any attempt to change or delete an audit record."""


class AuditQuerySet(models.QuerySet):
    """Blocks bulk mutation. Records can only be created."""

    def update(self, **kwargs):
        raise ImmutableAuditError("Audit records cannot be updated.")

    def delete(self):
        raise ImmutableAuditError("Audit records cannot be deleted.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableAuditError("Audit records cannot be updated.")


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    # Snapshot so the trail stays readable if the account is ever removed.
    actor_username = models.CharField(max_length=150, blank=True)
    church = models.ForeignKey(
        "churches.Church",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    action = models.CharField(max_length=64, choices=AuditAction.choices)
    target_type = models.CharField(max_length=100, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    objects = AuditQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["church", "-created_at"], name="audit_church_created_idx"),
            models.Index(fields=["action", "-created_at"], name="audit_action_created_idx"),
            models.Index(fields=["target_type", "target_id"], name="audit_target_idx"),
        ]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableAuditError("Audit records cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableAuditError("Audit records cannot be deleted.")
