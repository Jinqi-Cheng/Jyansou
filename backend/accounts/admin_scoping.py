from venues.models import Venue


def is_venue_staff(request):
    user = request.user
    return bool(
        user.is_authenticated
        and user.is_active
        and user.is_staff
        and (user.is_superuser or user.venue_id)
    )


class VenueStaffAdminMixin:
    """Grant venue staff operational access without Django permission setup."""

    staff_can_add = False
    staff_can_change = True
    staff_can_delete = False

    def has_module_permission(self, request):
        return is_venue_staff(request)

    def has_view_permission(self, request, obj=None):
        return is_venue_staff(request)

    def has_add_permission(self, request):
        if request.user.is_superuser:
            return super().has_add_permission(request)
        return is_venue_staff(request) and self.staff_can_add

    def has_change_permission(self, request, obj=None):
        if request.user.is_superuser:
            return super().has_change_permission(request, obj)
        return is_venue_staff(request) and self.staff_can_change

    def has_delete_permission(self, request, obj=None):
        if request.user.is_superuser:
            return super().has_delete_permission(request, obj)
        return is_venue_staff(request) and self.staff_can_delete


class SuperuserOnlyAdminMixin:
    superuser_can_add = True
    superuser_can_change = True
    superuser_can_delete = True

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser and self.superuser_can_add

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser and self.superuser_can_change

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and self.superuser_can_delete


def scope_to_staff_venue(request, queryset, lookup):
    if request.user.is_superuser:
        return queryset
    if not request.user.venue_id:
        return queryset.none()
    return queryset.filter(**{lookup: request.user.venue_id})


def available_venues(request):
    queryset = Venue.objects.all()
    if request.user.is_superuser:
        return queryset
    if not request.user.venue_id:
        return queryset.none()
    return queryset.filter(pk=request.user.venue_id)
