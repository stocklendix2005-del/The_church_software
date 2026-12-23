from django.urls import path

from . import views

app_name = "members"

urlpatterns = [
    path("", views.ChurchHomeView.as_view(), name="home"),
    path("membership/", views.MembershipStatusView.as_view(), name="status"),
    path("admin/members/", views.MemberListView.as_view(), name="list"),
    path(
        "admin/members/<uuid:pk>/<slug:action>/",
        views.MemberActionView.as_view(),
        name="action",
    ),
]
