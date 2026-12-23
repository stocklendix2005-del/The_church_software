from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.members.views import LandingView

handler403 = "config.views.error_403"
handler404 = "config.views.error_404"
handler500 = "config.views.error_500"

urlpatterns = [
    # Django admin is deliberately not at /admin/ (that path is used per-church below)
    # and does not register Member, role-assignment or audit data (see README).
    path("platform-admin/", admin.site.urls),
    path("", LandingView.as_view(), name="landing"),
    path("accounts/", include("apps.accounts.urls")),
    path("platform/", include("apps.churches.platform_urls")),
    path("api/v1/", include("apps.members.api_urls")),
    # Every church-scoped page lives under /c/<church_slug>/ and is authorised
    # against that church by the mixins in apps.permissions.mixins.
    path("c/<slug:church_slug>/", include("apps.members.urls")),
    path("c/<slug:church_slug>/", include("apps.churches.urls")),
    path("c/<slug:church_slug>/", include("apps.permissions.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
