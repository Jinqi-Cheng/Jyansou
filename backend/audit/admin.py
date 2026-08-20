from django.contrib import admin

from accounts.admin_scoping import VenueStaffAdminMixin, scope_to_staff_venue
from audit.models import AuditLog
from config.admin_sites import platform_admin_site, venue_admin_site


@admin.register(AuditLog, site=venue_admin_site)
@admin.register(AuditLog, site=platform_admin_site)
class AuditLogAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    staff_can_change = False
    list_display = (
        "created_at",
        "actor",
        "action",
        "object_type",
        "object_id",
        "venue",
    )
    list_filter = ("action", "object_type", "venue", "created_at")
    search_fields = (
        "object_id",
        "actor__username",
        "player__player_id",
        "=player__phone",
        "=match__id",
    )
    readonly_fields = (
        "actor",
        "venue",
        "player",
        "match",
        "action",
        "object_type",
        "object_id",
        "changes",
        "created_at",
    )
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(request, queryset, "venue_id")
