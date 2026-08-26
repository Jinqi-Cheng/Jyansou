from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.db.models import Exists, OuterRef, Q
from rest_framework.exceptions import ValidationError as DRFValidationError

from accounts.admin_scoping import (
    SuperuserOnlyAdminMixin,
    VenueStaffAdminMixin,
    available_venues,
    scope_to_staff_venue,
)
from accounts.models import (
    LegacyPlayerRecord,
    Player,
    PlayerAccessToken,
    PlayerVenueMembership,
    User,
    WeChatIdentity,
)
from accounts.services import (
    confirm_legacy_player_claim,
    sync_claimed_legacy_player_statistics,
)
from audit.models import AuditLog
from audit.services import record_admin_change
from config.admin_sites import platform_admin_site, venue_admin_site
from venues.models import VenueVisit


class WeChatIdentityInline(admin.StackedInline):
    model = WeChatIdentity
    extra = 0
    max_num = 1
    can_delete = False

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser


class PlayerVenueMembershipInline(admin.TabularInline):
    model = PlayerVenueMembership
    fields = ("venue", "joined_at", "last_selected_at")
    readonly_fields = ("joined_at", "last_selected_at")
    autocomplete_fields = ("venue",)
    extra = 0

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "venue":
            kwargs["queryset"] = available_venues(request)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(User, site=venue_admin_site)
@admin.register(User, site=platform_admin_site)
class JyansouUserAdmin(VenueStaffAdminMixin, UserAdmin):
    staff_can_add = True
    list_display = ("username", "email", "venue", "is_staff", "is_active")
    list_filter = ("is_active", "venue")
    fieldsets = UserAdmin.fieldsets + (
        ("雀庄范围", {"fields": ("venue",)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        (
            "账号设置",
            {"fields": ("email", "venue", "is_staff", "is_active")},
        ),
    )

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        queryset = scope_to_staff_venue(request, queryset, "venue_id")
        if not request.user.is_superuser:
            queryset = queryset.filter(is_superuser=False)
        return queryset

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "venue":
            kwargs["queryset"] = available_venues(request)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly_fields.extend(
                (
                    "venue",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            )
        return tuple(readonly_fields)

    def get_fieldsets(self, request, obj=None):
        if request.user.is_superuser:
            return super().get_fieldsets(request, obj)
        if obj is None:
            return (
                (
                    None,
                    {
                        "classes": ("wide",),
                        "fields": ("username", "password1", "password2"),
                    },
                ),
                ("账号信息", {"fields": ("email", "is_active")}),
            )
        return (
            (None, {"fields": ("username", "password")}),
            ("账号信息", {"fields": ("email", "is_active")}),
        )

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            obj.venue = request.user.venue
            obj.is_superuser = False
            obj.is_staff = True
        elif obj.venue_id and not obj.is_superuser:
            obj.is_staff = True
        super().save_model(request, obj, form, change)


@admin.register(Player, site=venue_admin_site)
@admin.register(Player, site=platform_admin_site)
class PlayerAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    list_display = (
        "player_id",
        "phone",
        "current_venue",
        "attendance_status",
        "status",
        "initialization_source",
        "created_at",
    )
    list_filter = ("status", "initialization_source", "current_venue")
    search_fields = ("player_id", "=phone")
    autocomplete_fields = ("current_venue",)
    readonly_fields = ("created_at", "updated_at")
    inlines = (WeChatIdentityInline, PlayerVenueMembershipInline)
    list_select_related = ("current_venue",)

    def get_queryset(self, request):
        queryset = super().get_queryset(request).annotate(
            _is_checked_in=Exists(
                VenueVisit.objects.filter(
                    player_id=OuterRef("pk"),
                    checked_out_at__isnull=True,
                )
            )
        )
        return scope_to_staff_venue(request, queryset, "current_venue_id")

    @admin.display(description="在场状态", ordering="_is_checked_in")
    def attendance_status(self, obj):
        return "已入场" if obj._is_checked_in else "未入场"

    def has_view_permission(self, request, obj=None):
        if not super().has_view_permission(request, obj):
            return False
        if request.user.is_superuser or obj is None:
            return True
        return obj.current_venue_id == request.user.venue_id

    def has_change_permission(self, request, obj=None):
        if not super().has_change_permission(request, obj):
            return False
        if request.user.is_superuser or obj is None:
            return True
        return obj.current_venue_id == request.user.venue_id

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "current_venue":
            kwargs["queryset"] = available_venues(request)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if obj and obj.match_participations.filter(is_active=True).exists():
            readonly_fields.extend(
                (
                    "player_id",
                    "phone",
                    "current_venue",
                    "status",
                    "initialization_source",
                )
            )
        if not request.user.is_superuser:
            readonly_fields.extend(("current_venue", "initialization_source"))
        return tuple(dict.fromkeys(readonly_fields))

    def save_model(self, request, obj, form, change):
        before = Player.objects.get(pk=obj.pk) if change else None
        super().save_model(request, obj, form, change)
        action = AuditLog.Action.CREATE if not change else AuditLog.Action.UPDATE
        if change and "phone" in form.changed_data:
            action = AuditLog.Action.PHONE_REBIND
        record_admin_change(
            actor=request.user,
            obj=obj,
            before=before,
            changed_fields=form.changed_data,
            action=action,
            venue=obj.current_venue,
            player=obj,
        )

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LegacyPlayerRecord, site=venue_admin_site)
@admin.register(LegacyPlayerRecord, site=platform_admin_site)
class LegacyPlayerRecordAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    staff_can_add = True
    list_display = (
        "player_id",
        "masked_phone",
        "source_venue",
        "current_rank",
        "current_pt",
        "current_r",
        "historical_statistics_status",
        "claim_status",
        "claimed_player",
    )
    list_filter = ("claim_status", "source_venue", "current_rank")
    search_fields = ("player_id", "=phone", "claimed_player__player_id")
    autocomplete_fields = ("source_venue",)
    actions = ("confirm_selected_claims",)
    readonly_fields = (
        "claim_status",
        "claimed_player",
        "confirmed_by",
        "confirmed_at",
        "created_at",
        "updated_at",
    )
    list_select_related = ("source_venue", "claimed_player", "confirmed_by")

    @admin.display(description="历史登记手机号")
    def masked_phone(self, obj):
        return f"{obj.phone[:3]}****{obj.phone[-4:]}"

    @admin.display(description="历史统计")
    def historical_statistics_status(self, obj):
        return "已完整" if obj.has_complete_historical_statistics else "待补录"

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        if not request.user.venue_id:
            return queryset.none()
        return queryset.filter(
            Q(source_venue_id=request.user.venue_id)
            | Q(claimed_player__current_venue_id=request.user.venue_id)
        ).distinct()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "source_venue":
            kwargs["queryset"] = available_venues(request)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly_fields.append("source_venue")
        if obj and obj.claim_status != LegacyPlayerRecord.ClaimStatus.UNCLAIMED:
            readonly_fields.extend(("player_id", "phone", "source_venue"))
        if obj and obj.claim_status != LegacyPlayerRecord.ClaimStatus.UNCLAIMED:
            readonly_fields.extend(
                ("current_rank", "current_pt", "current_r")
            )
        return tuple(dict.fromkeys(readonly_fields))

    def save_model(self, request, obj, form, change):
        before = LegacyPlayerRecord.objects.get(pk=obj.pk) if change else None
        if not request.user.is_superuser:
            obj.source_venue = request.user.venue
        super().save_model(request, obj, form, change)
        historical_fields = {
            "historical_total_matches",
            "historical_first_count",
            "historical_second_count",
            "historical_third_count",
            "historical_fourth_count",
            "historical_highest_score",
            "historical_average_score",
        }
        changed_fields = list(getattr(form, "changed_data", ()))
        if (
            obj.claim_status == LegacyPlayerRecord.ClaimStatus.CLAIMED
            and historical_fields.intersection(changed_fields)
        ):
            sync_claimed_legacy_player_statistics(legacy_record=obj)
        if change and changed_fields:
            record_admin_change(
                actor=request.user,
                obj=obj,
                before=before,
                changed_fields=changed_fields,
                venue=obj.source_venue,
                player=obj.claimed_player,
            )

    @admin.action(description="确认绑定所选历史档案")
    def confirm_selected_claims(self, request, queryset):
        confirmed = 0
        failed = []
        for record in queryset:
            try:
                confirm_legacy_player_claim(
                    legacy_record=record,
                    confirmed_by=request.user,
                )
                confirmed += 1
            except DRFValidationError as exc:
                failed.append(f"{record.player_id}：{exc.detail}")

        if confirmed:
            self.message_user(request, f"已确认 {confirmed} 份历史档案认领。")
        if failed:
            self.message_user(
                request,
                "；".join(failed),
                level="error",
            )

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PlayerAccessToken, site=platform_admin_site)
class PlayerAccessTokenAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    superuser_can_add = False
    superuser_can_change = False
    superuser_can_delete = False
    list_display = (
        "player",
        "created_at",
        "expires_at",
        "last_used_at",
        "revoked_at",
    )
    list_filter = ("expires_at", "revoked_at")
    search_fields = ("player__player_id",)
    readonly_fields = (
        "player",
        "token_hash",
        "expires_at",
        "last_used_at",
        "revoked_at",
        "created_at",
    )

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(
            request,
            queryset,
            "player__current_venue_id",
        )
