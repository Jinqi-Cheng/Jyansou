from django.contrib import admin
from django.db.models import F
from django.utils import timezone
from django.utils.html import format_html

from accounts.admin_scoping import available_venues, is_venue_staff
from config.admin_sites import platform_admin_site, venue_admin_site
from venues.admin_qr import qr_code_data_uri
from venues.models import Venue, VenueVisit
from venues.qr_codes import CHECK_IN, CHECK_OUT, create_attendance_qr_code


@admin.register(Venue, site=venue_admin_site)
@admin.register(Venue, site=platform_admin_site)
class VenueAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("name", "code")
    readonly_fields = (
        "code",
        "check_in_qr_preview",
        "check_out_qr_preview",
        "created_at",
        "updated_at",
    )
    actions = ("regenerate_check_in_qr", "regenerate_check_out_qr")

    @admin.display(description="入场二维码")
    def check_in_qr_preview(self, obj):
        return self._qr_preview(obj, CHECK_IN, "入场")

    @admin.display(description="出场二维码")
    def check_out_qr_preview(self, obj):
        return self._qr_preview(obj, CHECK_OUT, "出场")

    @staticmethod
    def _qr_preview(obj, action, label):
        if not obj or not obj.pk:
            return "保存雀庄后自动生成。"
        value = create_attendance_qr_code(venue=obj, action=action)
        data_uri = qr_code_data_uri(value)
        filename = f"{obj.code}-{action.lower()}.png"
        return format_html(
            '<a href="{}" download="{}">'
            '<img src="{}" width="240" height="240" alt="{}二维码">'
            "</a><p>点击二维码可下载；重新生成后，旧二维码立即失效。</p>",
            data_uri,
            filename,
            data_uri,
            label,
        )

    @admin.action(description="重新生成所选雀庄的入场二维码")
    def regenerate_check_in_qr(self, request, queryset):
        updated = queryset.update(
            check_in_qr_version=F("check_in_qr_version") + 1,
            updated_at=timezone.now(),
        )
        self.message_user(request, f"已重新生成 {updated} 个雀庄的入场二维码。")

    @admin.action(description="重新生成所选雀庄的出场二维码")
    def regenerate_check_out_qr(self, request, queryset):
        updated = queryset.update(
            check_out_qr_version=F("check_out_qr_version") + 1,
            updated_at=timezone.now(),
        )
        self.message_user(request, f"已重新生成 {updated} 个雀庄的出场二维码。")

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


@admin.register(VenueVisit, site=venue_admin_site)
@admin.register(VenueVisit, site=platform_admin_site)
class VenueVisitAdmin(admin.ModelAdmin):
    list_display = (
        "player",
        "player_phone",
        "venue",
        "attendance_status",
        "checked_in_at",
        "checked_out_at",
        "duration_display",
    )
    list_filter = ("venue", "checked_in_at", "checked_out_at")
    search_fields = ("player__player_id", "=player__phone")
    list_select_related = ("player", "venue")
    readonly_fields = (
        "venue",
        "player",
        "player_phone",
        "attendance_status",
        "checked_in_at",
        "checked_out_at",
        "duration_display",
        "created_at",
        "updated_at",
    )

    @admin.display(description="手机号", ordering="player__phone")
    def player_phone(self, obj):
        return obj.player.phone or "-"

    @admin.display(description="在场状态", ordering="checked_out_at")
    def attendance_status(self, obj):
        return "已入场" if obj.is_checked_in else "未入场"

    @admin.display(description="在场时长", ordering="duration_minutes")
    def duration_display(self, obj):
        if obj.duration_minutes is None:
            return "-"
        hours, minutes = divmod(obj.duration_minutes, 60)
        return f"{hours:02d}小时{minutes:02d}分钟"

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.user.is_superuser:
            return queryset
        if not request.user.venue_id:
            return queryset.none()
        return queryset.filter(venue_id=request.user.venue_id)

    def has_module_permission(self, request):
        return is_venue_staff(request)

    def has_view_permission(self, request, obj=None):
        if not is_venue_staff(request):
            return False
        if request.user.is_superuser or obj is None:
            return True
        return obj.venue_id == request.user.venue_id

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
