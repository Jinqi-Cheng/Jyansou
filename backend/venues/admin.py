from django.contrib import admin

from accounts.admin_scoping import available_venues, is_venue_staff
from config.admin_sites import platform_admin_site, venue_admin_site
from venues.models import Venue


@admin.register(Venue, site=venue_admin_site)
@admin.register(Venue, site=platform_admin_site)
class VenueAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("name", "code")
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        return available_venues(request)

    def has_module_permission(self, request):
        return is_venue_staff(request)

    def has_view_permission(self, request, obj=None):
        if not is_venue_staff(request):
            return False
        if request.user.is_superuser or obj is None:
            return True
        return obj.pk == request.user.venue_id

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        if not is_venue_staff(request):
            return False
        if request.user.is_superuser or obj is None:
            return True
        return obj.pk == request.user.venue_id

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
