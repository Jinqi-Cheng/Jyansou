from django.contrib import admin
from django.utils import timezone

from accounts.admin_scoping import VenueStaffAdminMixin, scope_to_staff_venue
from accounts.models import LegacyPlayerRecord, Player
from audit.models import AuditLog
from audit.services import record_admin_change
from config.admin_sites import platform_admin_site, venue_admin_site
from matches.models import Match
from ratings.models import PlayerStatistics, RatingProfile, RatingTransaction


@admin.register(RatingProfile, site=venue_admin_site)
@admin.register(RatingProfile, site=platform_admin_site)
class RatingProfileAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    list_display = (
        "player",
        "current_rank",
        "current_pt",
        "current_r",
        "r_calculation_matches",
        "initialized_by",
        "initialized_at",
    )
    list_filter = ("rating_system", "current_rank")
    search_fields = ("player__player_id", "=player__phone")
    autocomplete_fields = ("player",)
    readonly_fields = ("initialized_by", "initialized_at", "created_at", "updated_at")

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if obj and LegacyPlayerRecord.objects.filter(
            claimed_player=obj.player,
            claim_status=LegacyPlayerRecord.ClaimStatus.PENDING,
        ).exists():
            readonly_fields.extend(
                (
                    "rating_system",
                    "initial_rank",
                    "initial_pt",
                    "initial_r",
                    "current_rank",
                    "current_pt",
                    "current_r",
                    "r_calculation_matches",
                )
            )
        return tuple(dict.fromkeys(readonly_fields))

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

    def save_model(self, request, obj, form, change):
        before = RatingProfile.objects.get(pk=obj.pk) if change else None
        was_initialized = before.is_initialized if before else False

        if obj.is_initialized and not was_initialized:
            obj.initialized_by = request.user
            obj.initialized_at = timezone.now()

        super().save_model(request, obj, form, change)

        action = AuditLog.Action.CREATE if not change else AuditLog.Action.UPDATE
        if obj.is_initialized and not was_initialized:
            action = AuditLog.Action.INITIALIZE_RATING
            player = obj.player
            if player.status == Player.Status.PENDING_LEGACY_RATING:
                player.status = Player.Status.ACTIVE
                player.initialization_source = (
                    Player.InitializationSource.STAFF_LEGACY_ENTRY
                )
                player.save(
                    update_fields=("status", "initialization_source", "updated_at")
                )

            RatingTransaction.objects.create(
                player=obj.player,
                event_type=RatingTransaction.EventType.INITIAL_LEGACY,
                rank_after=obj.current_rank,
                pt_after=obj.current_pt,
                r_after=obj.current_r,
                note="由工作人员录入历史段位初始值",
                created_by=request.user,
            )
        elif before and obj.is_initialized and form.changed_data:
            RatingTransaction.objects.create(
                player=obj.player,
                event_type=RatingTransaction.EventType.MANUAL_CORRECTION,
                rank_before=before.current_rank,
                pt_before=before.current_pt,
                r_before=before.current_r,
                pt_delta=(
                    obj.current_pt - before.current_pt
                    if obj.current_pt is not None and before.current_pt is not None
                    else None
                ),
                r_delta=(
                    obj.current_r - before.current_r
                    if obj.current_r is not None and before.current_r is not None
                    else None
                ),
                rank_after=obj.current_rank,
                pt_after=obj.current_pt,
                r_after=obj.current_r,
                note="由工作人员在后台修正",
                created_by=request.user,
            )

        record_admin_change(
            actor=request.user,
            obj=obj,
            before=before,
            changed_fields=form.changed_data,
            action=action,
            venue=obj.player.current_venue,
            player=obj.player,
        )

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
