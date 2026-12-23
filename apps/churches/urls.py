from django.urls import path

from . import views

app_name = "churches"

urlpatterns = [
    path("admin/", views.ChurchAdminHomeView.as_view(), name="admin_home"),
    path("admin/church/", views.ChurchProfileView.as_view(), name="profile"),
]
