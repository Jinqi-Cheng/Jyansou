from django.contrib import admin

from accounts.admin_scoping import available_venues, is_venue_staff
from broadcasts.models import BroadcastMessage
from config.admin_sites import platform_admin_site, venue_admin_site


@admin.register(BroadcastMessage, site=venue_admin_site)
@admin.register(BroadcastMessage, site=platform_admin_site)
class BroadcastMessageAdmin(admin.ModelAdmin):
    list_display = (
        "event_type",
        "venue",
        "target_group",
        "status",
        "attempts",
        "created_at",
        "sent_at",
    )
    list_filter = ("status", "event_type", "venue")
    search_fields = ("target_group", "content", "deduplication_key")
    readonly_fields = (
        "id",
        "venue",
        "event_type",
        "deduplication_key",
        "target_group",
        "content",
        "payload",
        "status",
        "attempts",
        "available_at",
        "lease_token",
        "leased_until",
        "last_error",
        "sent_at",
        "created_at",
        "updated_at",
    )

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset.filter(venue__in=available_venues(request))

    def has_module_permission(self, request):
        return is_venue_staff(request)

    def has_view_permission(self, request, obj=None):
        if not is_venue_staff(request):
            return False
        return request.user.is_superuser or obj is None or obj.venue_id == request.user.venue_id

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
