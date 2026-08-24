from django.utils import timezone
from rest_framework import serializers

from venues.models import Venue, VenueVisit


class VenueSerializer(serializers.ModelSerializer):
    class Meta:
        model = Venue
        fields = ("id", "name", "code")


class AttendanceScanSerializer(serializers.Serializer):
    qr_code = serializers.CharField(max_length=2048, trim_whitespace=True)


class VenueVisitSerializer(serializers.ModelSerializer):
    venue = VenueSerializer(read_only=True)
    status = serializers.SerializerMethodField()
    checked_in_at_display = serializers.SerializerMethodField()
    checked_out_at_display = serializers.SerializerMethodField()
    duration_display = serializers.SerializerMethodField()

    class Meta:
        model = VenueVisit
        fields = (
            "id",
            "venue",
            "status",
            "checked_in_at",
            "checked_in_at_display",
            "checked_out_at",
            "checked_out_at_display",
            "duration_minutes",
            "duration_display",
        )

    def get_status(self, obj):
        return "CHECKED_IN" if obj.is_checked_in else "CHECKED_OUT"

    def get_checked_in_at_display(self, obj):
        return self._format_datetime(obj.checked_in_at)

    def get_checked_out_at_display(self, obj):
        return self._format_datetime(obj.checked_out_at)

    def get_duration_display(self, obj):
        if obj.duration_minutes is None:
            return None
        hours, minutes = divmod(obj.duration_minutes, 60)
        return f"{hours:02d}小时{minutes:02d}分钟"

    @staticmethod
    def _format_datetime(value):
        if value is None:
            return None
        return timezone.localtime(value).strftime("%Y年%m月%d日 %H:%M")
