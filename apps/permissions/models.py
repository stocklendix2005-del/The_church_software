import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.churches.scoping import ChurchOwnedModel


class Permission(models.Model):
    """A single capability, e.g. 'membership.manage'. Catalogue lives in registry.py."""

    codename = models.CharField(max_length=64, unique=True)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["codename"]

    def __str__(self):
        return self.codename


class Role(models.Model):
    """A reusable bundle of permissions. Roles are global; ASSIGNMENTS are per church."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)
    permissions = models.ManyToManyField(Permission, related_name="roles", blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ChurchRoleAssignment(ChurchOwnedModel):
    """Grants `role` to `user` inside ONE church. The same user can hold other roles elsewhere."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="church_role_assignments"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["role__name", "assigned_at"]
        indexes = [models.Index(fields=["church", "user"], name="perm_assign_church_user_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["church", "user", "role"], name="perm_one_assignment_per_role"
            ),
        ]

    def __str__(self):
        return f"{self.user} is {self.role} at {self.church}"


class SupportAccessGrant(ChurchOwnedModel):
    """Explicit, time-limited, logged permission for a platform admin to view one church."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    grantee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="support_grants"
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    reason = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["church", "grantee"], name="perm_support_church_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(expires_at__gt=F("created_at")), name="perm_support_expiry_after_start"
            ),
        ]

    def __str__(self):
        return f"Support access for {self.grantee} to {self.church} until {self.expires_at:%Y-%m-%d %H:%M}"

    @property
    def is_active(self):
        return self.revoked_at is None and self.expires_at > timezone.now()
