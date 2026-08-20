from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils import timezone

from accounts.admin_scoping import (
    SuperuserOnlyAdminMixin,
    VenueStaffAdminMixin,
    available_venues,
    is_venue_staff,
    scope_to_staff_venue,
)
from accounts.models import Player, User
from audit.models import AuditLog
from audit.services import record_admin_change
from config.admin_sites import platform_admin_site, venue_admin_site
from matches.models import Match, MatchParticipant
from matches.services import rebuild_player_statistics


class MatchParticipantInlineFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return

        forms = [
            form
            for form in self.forms
            if form.cleaned_data and not form.cleaned_data.get("DELETE", False)
        ]
        if len(forms) > 4:
            raise ValidationError("一场对局最多只能有四名玩家。")

        if self.instance.status != Match.Status.COMPLETED:
            return

        if len(forms) != 4:
            raise ValidationError("完成对局前必须有且仅有四名玩家。")
        scores = [form.cleaned_data.get("final_score") for form in forms]
        if any(score is None for score in scores):
            raise ValidationError("完成对局前必须填写四名玩家的最终得分。")
        if sum(scores) != 100_000:
            raise ValidationError("四名玩家的最终得分之和必须等于 100000。")
        if len(set(scores)) != 4:
            raise ValidationError("同分顺位规则尚未确定，暂时不能结算同分对局。")


class MatchParticipantInline(admin.TabularInline):
    model = MatchParticipant
    formset = MatchParticipantInlineFormSet
    fields = ("seat", "player", "final_score", "rank", "pt_delta", "r_delta")
    readonly_fields = ("rank", "pt_delta", "r_delta")
    autocomplete_fields = ("player",)
    extra = 4
    min_num = 4
    max_num = 4
    validate_min = True
    can_delete = False

    def has_view_permission(self, request, obj=None):
        return is_venue_staff(request)

    def has_change_permission(self, request, obj=None):
        return is_venue_staff(request)

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status != Match.Status.IN_PROGRESS:
            return ("seat", "player", "final_score", "rank", "pt_delta", "r_delta")
        if request.user.is_superuser:
            return self.readonly_fields
        return ("seat", "player", "rank", "pt_delta", "r_delta")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "player" and not request.user.is_superuser:
            kwargs["queryset"] = Player.objects.filter(
                current_venue_id=request.user.venue_id,
                status=Player.Status.ACTIVE,
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Match, site=venue_admin_site)
@admin.register(Match, site=platform_admin_site)
class MatchAdmin(VenueStaffAdminMixin, admin.ModelAdmin):
    list_display = (
        "short_id",
        "venue",
        "status",
        "created_by",
        "started_at",
        "completed_at",
    )
    list_filter = ("status", "venue", "automatic_seating", "started_at")
    search_fields = ("=id", "created_by__player_id")
    autocomplete_fields = ("venue", "created_by", "cancelled_by")
    readonly_fields = (
        "id",
        "completed_at",
        "cancelled_at",
        "cancelled_by",
        "created_at",
        "updated_at",
    )
    inlines = (MatchParticipantInline,)
    date_hierarchy = "started_at"
    list_select_related = ("venue", "created_by")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(request, queryset, "venue_id")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "venue":
            kwargs["queryset"] = available_venues(request)
        if db_field.name == "created_by" and not request.user.is_superuser:
            kwargs["queryset"] = Player.objects.filter(
                current_venue_id=request.user.venue_id,
                status=Player.Status.ACTIVE,
            )
        if db_field.name == "cancelled_by" and not request.user.is_superuser:
            kwargs["queryset"] = User.objects.filter(venue_id=request.user.venue_id)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly_fields.extend(
                (
                    "venue",
                    "created_by",
                    "automatic_seating",
                    "ruleset_code",
                    "ruleset_version",
                    "started_at",
                )
            )
        return tuple(readonly_fields)

    @admin.display(description="对局 ID")
    def short_id(self, obj):
        return str(obj.id)[:8]

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return request.user.is_superuser

    def save_model(self, request, obj, form, change):
        before = Match.objects.get(pk=obj.pk) if change else None
        previous_status = before.status if before else None

        if obj.status == Match.Status.CANCELLED and previous_status != obj.status:
            obj.cancelled_at = timezone.now()
            obj.cancelled_by = request.user
        if obj.status == Match.Status.COMPLETED and previous_status != obj.status:
            obj.completed_at = timezone.now()

        super().save_model(request, obj, form, change)

        action = AuditLog.Action.CREATE if not change else AuditLog.Action.UPDATE
        if obj.status == Match.Status.CANCELLED and previous_status != obj.status:
            action = AuditLog.Action.CANCEL_MATCH
        record_admin_change(
            actor=request.user,
            obj=obj,
            before=before,
            changed_fields=form.changed_data,
            action=action,
            venue=obj.venue,
            player=obj.created_by,
            match=obj,
        )

    def save_related(self, request, form, formsets, change):
        participant_data_changed = any(formset.has_changed() for formset in formsets)
        super().save_related(request, form, formsets, change)
        if form.instance.status == Match.Status.COMPLETED:
            form.instance.assign_ranks()
            participants = list(
                form.instance.participants.select_related("player").all()
            )
            for participant in participants:
                rebuild_player_statistics(participant.player)
            if participant_data_changed:
                AuditLog.objects.create(
                    actor=request.user,
                    venue=form.instance.venue,
                    player=form.instance.created_by,
                    match=form.instance,
                    action=AuditLog.Action.UPDATE,
                    object_type=form.instance._meta.label,
                    object_id=str(form.instance.pk),
                    changes={
                        "scores": {
                            participant.player.player_id: participant.final_score
                            for participant in participants
                        }
                    },
                )


@admin.register(MatchParticipant, site=platform_admin_site)
class MatchParticipantAdmin(SuperuserOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("match", "seat", "player", "final_score", "rank")
    list_filter = ("seat", "match__status", "match__venue")
    search_fields = ("player__player_id", "=match__id")
    autocomplete_fields = ("match", "player")
    readonly_fields = ("rank", "pt_delta", "r_delta", "created_at", "updated_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return scope_to_staff_venue(request, queryset, "match__venue_id")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            if db_field.name == "match":
                kwargs["queryset"] = Match.objects.filter(
                    venue_id=request.user.venue_id
                )
            if db_field.name == "player":
                kwargs["queryset"] = Player.objects.filter(
                    current_venue_id=request.user.venue_id,
                    status=Player.Status.ACTIVE,
                )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_delete_permission(self, request, obj=None):
        return False
