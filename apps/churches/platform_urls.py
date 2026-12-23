from django.urls import path

from . import platform_views

app_name = "platform"

urlpatterns = [
    path("churches/", platform_views.PlatformChurchListView.as_view(), name="churches"),
    path(
        "churches/<uuid:pk>/status/",
        platform_views.PlatformChurchStatusView.as_view(),
        name="church_status",
    ),
]
