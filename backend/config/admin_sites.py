from django.contrib.admin import AdminSite
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


class PlatformAdminAuthenticationForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser:
            raise ValidationError(
                _("该账号不能登录平台总后台。"),
                code="invalid_login",
            )


class VenueAdminAuthenticationForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.is_superuser or not user.venue_id:
            raise ValidationError(
                _("该账号不能登录雀庄后台。"),
                code="invalid_login",
            )


class PlatformAdminSite(AdminSite):
    site_header = "谷喵平台总后台"
    site_title = "谷喵平台总后台"
    index_title = "平台管理"
    login_form = PlatformAdminAuthenticationForm

    def has_permission(self, request):
        user = request.user
        return bool(
            user.is_authenticated
            and user.is_active
            and user.is_staff
            and user.is_superuser
        )


class VenueAdminSite(AdminSite):
    site_header = "谷喵雀庄后台"
    site_title = "谷喵雀庄后台"
    index_title = "雀庄运营管理"
    login_form = VenueAdminAuthenticationForm

    def has_permission(self, request):
        user = request.user
        return bool(
            user.is_authenticated
            and user.is_active
            and user.is_staff
            and not user.is_superuser
            and user.venue_id
        )

    def each_context(self, request):
        context = super().each_context(request)
        if self.has_permission(request):
            context["site_header"] = f"谷喵雀庄后台 · {request.user.venue.name}"
        return context


platform_admin_site = PlatformAdminSite(name="platform_admin")
venue_admin_site = VenueAdminSite(name="venue_admin")
