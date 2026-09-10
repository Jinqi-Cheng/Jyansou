from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts.models import (
    Player,
    phone_validator,
    player_id_validator,
    stored_phone_validator,
)
from ratings.serializers import PlayerStatisticsSerializer, RatingProfileSerializer
from venues.models import Venue
from venues.serializers import VenueSerializer


class PlayerSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Player
        fields = ("player_id", "status")


class WeChatLoginSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=128, trim_whitespace=True)


class WeChatRegistrationSerializer(serializers.Serializer):
    registration_token = serializers.CharField(max_length=128, trim_whitespace=True)
    player_id = serializers.CharField(
        min_length=2,
        max_length=16,
        trim_whitespace=True,
        validators=(player_id_validator,),
        required=False,
        allow_blank=True,
    )
    phone = serializers.CharField(
        min_length=11,
        max_length=11,
        trim_whitespace=True,
        validators=(stored_phone_validator,),
    )
    venue_id = serializers.PrimaryKeyRelatedField(
        source="venue",
        queryset=Venue.objects.filter(status=Venue.Status.ACTIVE),
    )
    is_legacy_player = serializers.BooleanField()

    def validate(self, attrs):
        if not attrs["is_legacy_player"] and not attrs.get("player_id"):
            raise serializers.ValidationError(
                {"player_id": "新玩家需要先设置玩家 ID。"}
            )
        if not attrs["is_legacy_player"]:
            try:
                phone_validator(attrs["phone"])
            except DjangoValidationError as exc:
                raise serializers.ValidationError(
                    {"phone": exc.messages}
                ) from exc
        return attrs


class UseDefaultRatingSerializer(serializers.Serializer):
    player_id = serializers.CharField(
        min_length=2,
        max_length=16,
        trim_whitespace=True,
        validators=(player_id_validator,),
    )
    phone = serializers.CharField(
        min_length=11,
        max_length=11,
        trim_whitespace=True,
        validators=(phone_validator,),
    )


def mask_phone(phone):
    if not phone:
        return None
    return f"{phone[:3]}****{phone[-4:]}"


class MeSerializer(serializers.ModelSerializer):
    phone = serializers.SerializerMethodField()
    current_venue = VenueSerializer(read_only=True)
    rating = RatingProfileSerializer(source="rating_profile", read_only=True)
    statistics = PlayerStatisticsSerializer(read_only=True)
    attendance_status = serializers.SerializerMethodField()

    class Meta:
        model = Player
        fields = (
            "player_id",
            "phone",
            "status",
            "initialization_source",
            "current_venue",
            "attendance_status",
            "rating",
            "statistics",
        )

    def get_phone(self, obj):
        return mask_phone(obj.phone)

    def get_attendance_status(self, obj):
        is_checked_in = obj.venue_visits.filter(
            checked_out_at__isnull=True,
        ).exists()
        return "CHECKED_IN" if is_checked_in else "CHECKED_OUT"

class CurrentVenueUpdateSerializer(serializers.Serializer):
    venue_id = serializers.PrimaryKeyRelatedField(
        source="venue",
        queryset=Venue.objects.filter(status=Venue.Status.ACTIVE),
    )

    def update(self, instance, validated_data):
        instance.current_venue = validated_data["venue"]
        try:
            instance.full_clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc
        instance.save()
        return instance

    def create(self, validated_data):
        raise NotImplementedError
