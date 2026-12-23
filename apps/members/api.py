from rest_framework import generics, serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.permissions.drf import HasChurchPermission

from .models import Member


class MemberSerializer(serializers.ModelSerializer):
    # Deliberately excludes email and phone: the list needs only what administrators act on.
    username = serializers.CharField(source="user.username", read_only=True)
    full_name = serializers.CharField(source="user.get_full_name", read_only=True)

    class Meta:
        model = Member
        fields = ["id", "member_number", "status", "registered_at", "approved_at", "username", "full_name"]
        read_only_fields = fields


class ChurchMemberListAPIView(generics.ListAPIView):
    """GET /api/v1/churches/<slug>/members/ - limited to that church and to membership.view."""

    serializer_class = MemberSerializer
    permission_classes = [IsAuthenticated, HasChurchPermission]
    required_permission = "membership.view"

    def get_queryset(self):
        return (
            Member.objects.for_church(self.church).select_related("user").order_by("registered_at", "pk")
        )


class MeAPIView(APIView):
    """GET /api/v1/me/ - the caller's own account and membership statuses."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        memberships = Member.objects.filter(user=request.user).select_related("church")
        return Response(
            {
                "id": str(request.user.pk),
                "username": request.user.username,
                "memberships": [
                    {"church": m.church.slug, "church_name": m.church.name, "status": m.status}
                    for m in memberships
                ],
            }
        )
