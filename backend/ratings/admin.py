from django.contrib import admin

from accounts.admin_scoping import VenueStaffAdminMixin, scope_to_staff_venue
from accounts.models import Player
from config.admin_sites import platform_admin_site, venue_admin_site
from matches.models import Match
from ratings.models import PlayerStatistics, RatingProfile, RatingTransaction


@admin.register(RatingProfile, site=venue_admin_site)
@admin.register(RatingProfile, site=platform_admin_site)
class RatingProfileAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    staff_can_change = False
    list_display = (
        "player",
        "current_rank",
        "current_pt",
        "current_r",
        "initialized_by",
        "initialized_at",
    )
    list_filter = ("rating_system", "current_rank")
    search_fields = ("player__player_id", "=player__phone")
    autocomplete_fields = ("player",)
    readonly_fields = (
        "player",
        "rating_system",
        "initial_rank",
        "initial_pt",
        "initial_r",
        "current_rank",
        "current_pt",
        "current_r",
        "initialized_by",
        "initialized_at",
        "created_at",
        "updated_at",
    )

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(
            request,
            queryset,
            "player__current_venue_id",
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "player" and not request.user.is_superuser:
            kwargs["queryset"] = Player.objects.filter(
                current_venue_id=request.user.venue_id
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False


@admin.register(RatingTransaction, site=venue_admin_site)
@admin.register(RatingTransaction, site=platform_admin_site)
class RatingTransactionAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    staff_can_change = False
    list_display = (
        "player",
        "event_type",
        "match",
        "pt_delta",
        "r_delta",
        "created_at",
    )
    list_filter = ("event_type", "ruleset_version", "created_at")
    search_fields = ("player__player_id", "=match__id")
    autocomplete_fields = ("player", "match")
    readonly_fields = ("created_at",)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(
            request,
            queryset,
            "player__current_venue_id",
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            if db_field.name == "player":
                kwargs["queryset"] = Player.objects.filter(
                    current_venue_id=request.user.venue_id
                )
            if db_field.name == "match":
                kwargs["queryset"] = Match.objects.filter(
                    venue_id=request.user.venue_id
                )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PlayerStatistics, site=venue_admin_site)
@admin.register(PlayerStatistics, site=platform_admin_site)
class PlayerStatisticsAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    staff_can_change = False
    list_display = (
        "player",
        "total_matches",
        "highest_score",
        "average_score",
        "updated_at",
    )
    search_fields = ("player__player_id",)
    autocomplete_fields = ("player",)
    readonly_fields = (
        "total_matches",
        "historical_matches",
        "historical_highest_score",
        "historical_average_score",
        "historical_first_count",
        "historical_second_count",
        "historical_third_count",
        "historical_fourth_count",
        "highest_score",
        "average_score",
        "first_count",
        "second_count",
        "third_count",
        "fourth_count",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(
            request,
            queryset,
            "player__current_venue_id",
        )
