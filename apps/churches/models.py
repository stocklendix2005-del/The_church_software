import uuid

from django.db import models
from django.db.models import Q
from django.utils.text import slugify

from apps.accounts.models import phone_validator


class ChurchStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    DEACTIVATED = "deactivated", "Deactivated"


class Church(models.Model):
    """A tenant. Every church-owned record elsewhere has a FK to this table."""

    Status = ChurchStatus

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    # Used in URLs (/c/<slug>/). Generated from the name on first save.
    slug = models.SlugField(max_length=60, unique=True, blank=True)
    registration_number = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=255, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    logo = models.ImageField(upload_to="church_logos/", blank=True)
    status = models.CharField(
        max_length=12, choices=ChurchStatus.choices, default=ChurchStatus.PENDING
    )
    # Last issued member number; incremented under a row lock at approval time.
    member_counter = models.PositiveIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "churches"
        indexes = [models.Index(fields=["status"], name="churches_status_idx")]
        constraints = [
            # Registration number is optional, but unique when supplied.
            models.UniqueConstraint(
                fields=["registration_number"],
                condition=~Q(registration_number=""),
                name="churches_registration_number_unique",
            ),
            models.CheckConstraint(
                condition=Q(status__in=ChurchStatus.values),
                name="churches_status_valid",
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_active(self):
        return self.status == ChurchStatus.ACTIVE

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._generate_unique_slug()
        super().save(*args, **kwargs)

    def _generate_unique_slug(self):
        base = slugify(self.name)[:50] or "church"
        slug, counter = base, 2
        while Church.objects.filter(slug=slug).exists():
            slug = f"{base}-{counter}"
            counter += 1
        return slug
