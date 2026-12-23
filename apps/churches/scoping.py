"""Reusable tenant-isolation building blocks.

Every church-owned model inherits ChurchOwnedModel, which gives it a required
`church` foreign key and a manager whose `for_church()` is the ONLY sanctioned way
to query tenant data in views, services and serializers.

    Member.objects.for_church(church)            # queryset limited to one tenant
    get_object_or_404(Member.objects.for_church(church), pk=pk)   # cross-church -> 404

The `church` itself always comes from the URL slug and is then authorised against
the logged-in user (apps.permissions.mixins). It is never read from POST data.
"""
from django.core.exceptions import PermissionDenied
from django.db import models


class ChurchScopedQuerySet(models.QuerySet):
    def for_church(self, church):
        if church is None or church.pk is None:
            raise ValueError("A saved church is required to scope a query.")
        return self.filter(church=church)


class ChurchOwnedModel(models.Model):
    church = models.ForeignKey(
        "churches.Church",
        on_delete=models.PROTECT,
        related_name="%(app_label)s_%(class)s_set",
    )

    objects = ChurchScopedQuerySet.as_manager()

    class Meta:
        abstract = True


def ensure_same_church(obj, church):
    """Write-side guard: refuse to act on an object owned by a different church."""
    if obj.church_id != church.pk:
        raise PermissionDenied("This record belongs to a different church.")
