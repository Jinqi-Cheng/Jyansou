from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError
from django import forms
from django.forms.models import BaseInlineFormSet
from django.db.models import Case, IntegerField, Value, When
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.contrib.admin.utils import quote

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
from matches.services import invalidate_completed_match, rebuild_player_statistics


class MatchAdminForm(forms.ModelForm):
    class Meta:
        model = Match
        fields = "__all__"

    def clean_status(self):
        status = self.cleaned_data["status"]
        if self.instance.pk:
            previous_status = Match.objects.filter(pk=self.instance.pk).values_list(
                "status", flat=True
            ).first()
            if (
                previous_status == Match.Status.IN_PROGRESS
                and status == Match.Status.COMPLETED
            ):
                raise ValidationError("成绩只能由本场玩家在小程序中提交并完成结算。")
        return status


class InvalidateMatchForm(forms.Form):
    reason = forms.CharField(
        label="无效原因",
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="原因会永久保存在对局和审计日志中。",
    )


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
        if any(score % 100 != 0 for score in scores):
            raise ValidationError("四名玩家的最终得分必须是 100 的整数倍。")


class MatchParticipantInline(admin.TabularInline):
    model = MatchParticipant
    template = "admin/matches/matchparticipant/tabular.html"
    formset = MatchParticipantInlineFormSet
    fields = ("seat", "player", "final_score", "rank", "pt_delta", "r_delta")
    readonly_fields = ("rank", "pt_delta", "r_delta")
    autocomplete_fields = ("player",)
    extra = 4
    min_num = 4
    max_num = 4
    validate_min = True
    can_delete = False

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _seat_order=Case(
                When(seat=MatchParticipant.Seat.EAST, then=Value(0)),
                When(seat=MatchParticipant.Seat.SOUTH, then=Value(1)),
                When(seat=MatchParticipant.Seat.WEST, then=Value(2)),
                When(seat=MatchParticipant.Seat.NORTH, then=Value(3)),
                default=Value(4),
                output_field=IntegerField(),
            )
        ).order_by("_seat_order")

    def has_view_permission(self, request, obj=None):
        return is_venue_staff(request)

    def has_change_permission(self, request, obj=None):
        return is_venue_staff(request)

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        if obj:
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
    form = MatchAdminForm
    list_display = (
        "short_id",
        "venue",
        "status",
        "created_by",
        "started_at",
        "completed_at",
        "validity_display",
        "score_submitted_by",
        "score_submitted_at",
    )
    list_filter = ("status", "is_valid", "venue", "automatic_seating", "started_at")
    search_fields = ("=id", "created_by__player_id")
    autocomplete_fields = ("venue", "created_by", "cancelled_by")
    readonly_fields = (
        "id",
        "completed_at",
        "is_valid",
        "invalidated_at",
        "invalidated_by",
        "invalid_reason",
        "score_submitted_by",
        "score_submitted_at",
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
        if obj or not request.user.is_superuser:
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

    @admin.display(description="对局是否有效", boolean=True, ordering="is_valid")
    def validity_display(self, obj):
        return obj.is_valid

    def get_urls(self):
        urls = super().get_urls()
        if self.admin_site.name != "platform_admin":
            return urls
        opts = self.model._meta
        custom_urls = [
            path(
                "<path:object_id>/invalidate/",
                self.admin_site.admin_view(self.invalidate_match_view),
                name=f"{opts.app_label}_{opts.model_name}_invalidate",
            )
        ]
        return custom_urls + urls

    def render_change_form(self, request, context, *args, **kwargs):
        obj = kwargs.get("obj")
        context["show_invalidate_match_button"] = bool(
            self.admin_site.name == "platform_admin"
            and request.user.is_superuser
            and obj
            and obj.status == Match.Status.COMPLETED
            and obj.is_valid is True
        )
        if context["show_invalidate_match_button"]:
            opts = self.model._meta
            context["invalidate_match_url"] = reverse(
                f"{self.admin_site.name}:{opts.app_label}_{opts.model_name}_invalidate",
                args=(quote(obj.pk),),
            )
        return super().render_change_form(request, context, *args, **kwargs)

    def invalidate_match_view(self, request, object_id):
        if self.admin_site.name != "platform_admin" or not request.user.is_superuser:
            raise PermissionDenied
        match = self.get_object(request, object_id)
        if match is None:
            raise PermissionDenied
        if match.status != Match.Status.COMPLETED or match.is_valid is not True:
            self.message_user(request, "只有有效的已结束对局可以设为无效。", level="error")
            return HttpResponseRedirect(
                reverse(
                    f"{self.admin_site.name}:matches_match_change",
                    args=(quote(match.pk),),
                )
            )

        form = InvalidateMatchForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            try:
                invalidate_completed_match(
                    match_id=match.pk,
                    invalidated_by=request.user,
                    reason=form.cleaned_data["reason"],
                )
            except Exception as exc:
                if hasattr(exc, "detail"):
                    form.add_error(None, str(exc.detail[0]))
                else:
                    raise
            else:
                self.message_user(
                    request,
                    "该对局已设为无效，所有有效对局已重新结算。",
                    level="success",
                )
                return HttpResponseRedirect(
                    reverse(
                        f"{self.admin_site.name}:matches_match_change",
                        args=(quote(match.pk),),
                    )
                )

        context = {
            **self.admin_site.each_context(request),
            "title": "将该对局设为无效",
            "opts": self.model._meta,
            "original": match,
            "match": match,
            "form": form,
            "media": self.media + form.media,
        }
        return TemplateResponse(
            request,
            "admin/matches/match/invalidate_confirmation.html",
            context,
        )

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
        if obj.status == Match.Status.CANCELLED and previous_status != obj.status:
            obj.participants.update(is_active=False)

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

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if obj:
            readonly_fields.extend(("match", "player", "seat", "final_score"))
        return tuple(dict.fromkeys(readonly_fields))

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
