from django.urls import path

from . import views

app_name = "permissions"

urlpatterns = [
    path("admin/roles/", views.RoleAssignmentsView.as_view(), name="roles"),
    path("admin/roles/<uuid:pk>/remove/", views.RoleRemoveView.as_view(), name="role_remove"),
]
