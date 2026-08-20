"""URL configuration for the Jyansou backend."""

from django.urls import include, path

from config.admin_sites import platform_admin_site, venue_admin_site
from config.views import health


urlpatterns = [
    path("admin/", platform_admin_site.urls),
    path("venue/", venue_admin_site.urls),
    path("api/v1/health/", health, name="api-health"),
    path("api/v1/", include("config.api_urls")),
]
