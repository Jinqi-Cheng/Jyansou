"""URL configuration for the Jyansou backend."""

from django.contrib import admin
from django.urls import include, path

from config.views import health

admin.site.site_header = "谷喵雀庄助手后台"
admin.site.site_title = "谷喵雀庄助手后台"
admin.site.index_title = "运营管理"


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", health, name="api-health"),
    path("api/v1/", include("config.api_urls")),
]
