import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.churches.scoping import ChurchOwnedModel


class MembershipStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    SUSPENDED = "suspended", "Suspended"
    DEACTIVATED = "deactivated", "Deactivated"


class Member(ChurchOwnedModel):
    """Links a user account to ONE church. A user may hold several (one per church)."""

    Status = MembershipStatus

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships"
    )
    # Assigned at approval; unique within a church.
    member_number = models.CharField(max_length=20, null=True, blank=True)
    status = models.CharField(
        max_length=12, choices=MembershipStatus.choices, default=MembershipStatus.PENDING
    )
    registered_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_memberships",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # Required when rejected or suspended.
    status_reason = models.TextField(blank=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-registered_at"]
        indexes = [
            models.Index(fields=["church", "status"], name="members_church_status_idx"),
            models.Index(fields=["user", "status"], name="members_user_status_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["church", "user"], name="members_one_membership_per_user_church"
            ),
            models.UniqueConstraint(
                fields=["church", "member_number"],
                condition=Q(member_number__isnull=False),
                name="members_number_unique_per_church",
            ),
            models.CheckConstraint(
                condition=Q(status__in=MembershipStatus.values),
                name="members_status_valid",
            ),
            models.CheckConstraint(
                condition=~Q(status=MembershipStatus.APPROVED)
                | (Q(approved_by__isnull=False) & Q(approved_at__isnull=False)),
                name="members_approved_has_approver",
            ),
            models.CheckConstraint(
                condition=~Q(
                    status__in=[MembershipStatus.REJECTED, MembershipStatus.SUSPENDED]
                )
                | ~Q(status_reason=""),
                name="members_reason_required",
            ),
        ]

    def __str__(self):
        return f"{self.user} @ {self.church} ({self.status})"

    @property
    def is_approved(self):
        return self.status == MembershipStatus.APPROVED

    def clean(self):
        errors = {}
        if self.status in (MembershipStatus.REJECTED, MembershipStatus.SUSPENDED):
            if not self.status_reason.strip():
                errors["status_reason"] = "A reason is required for this status."
        if self.status == MembershipStatus.APPROVED:
            if not (self.approved_by_id and self.approved_at):
                errors["status"] = "Approval must record the approver and the approval time."
        if errors:
            raise ValidationError(errors)
