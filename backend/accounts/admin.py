from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from accounts.admin_scoping import (
    SuperuserOnlyAdminMixin,
    VenueStaffAdminMixin,
    available_venues,
    scope_to_staff_venue,
)
from accounts.models import (
    Player,
    PlayerAccessToken,
    PlayerVenueMembership,
    User,
    WeChatIdentity,
)
from audit.models import AuditLog
from audit.services import record_admin_change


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


@admin.register(User)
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


@admin.register(Player)
class PlayerAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    list_display = (
        "player_id",
        "phone",
        "current_venue",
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
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(request, queryset, "current_venue_id")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "current_venue":
            kwargs["queryset"] = available_venues(request)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly_fields.extend(("current_venue", "initialization_source"))
        return tuple(readonly_fields)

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


@admin.register(PlayerVenueMembership)
class PlayerVenueMembershipAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("player", "venue", "joined_at", "last_selected_at")
    list_filter = ("venue",)
    search_fields = ("player__player_id", "venue__name")
    autocomplete_fields = ("player", "venue")
    readonly_fields = ("joined_at", "last_selected_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(request, queryset, "venue_id")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "venue":
            kwargs["queryset"] = available_venues(request)
        if db_field.name == "player" and not request.user.is_superuser:
            kwargs["queryset"] = Player.objects.filter(
                current_venue_id=request.user.venue_id
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(PlayerAccessToken)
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
