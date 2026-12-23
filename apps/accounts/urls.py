from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.TCSLoginView.as_view(), name="login"),
    path("logout/", views.TCSLogoutView.as_view(), name="logout"),
    path("register/", views.RegisterView.as_view(), name="register"),
    path("password-reset/", views.TCSPasswordResetView.as_view(), name="password_reset"),
    path(
        "password-reset/done/",
        views.TCSPasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/",
        views.TCSPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/complete/",
        views.TCSPasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
]
