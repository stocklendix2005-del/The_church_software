from django.urls import path

from . import api

urlpatterns = [
    path("me/", api.MeAPIView.as_view(), name="api_me"),
    path(
        "churches/<slug:church_slug>/members/",
        api.ChurchMemberListAPIView.as_view(),
        name="api_church_members",
    ),
]
