from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts.models import Player
from ratings.serializers import PlayerStatisticsSerializer, RatingProfileSerializer
from venues.models import Venue
from venues.serializers import VenueSerializer


def mask_phone(phone):
    if not phone or len(phone) < 7:
        return phone
    return f"{phone[:3]}****{phone[-4:]}"


class PlayerSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Player
        fields = ("player_id", "status")


class WeChatLoginSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=128, trim_whitespace=True)


class MeSerializer(serializers.ModelSerializer):
    phone = serializers.SerializerMethodField()
    current_venue = VenueSerializer(read_only=True)
    rating = RatingProfileSerializer(source="rating_profile", read_only=True)
    statistics = PlayerStatisticsSerializer(read_only=True)

    class Meta:
        model = Player
        fields = (
            "player_id",
            "phone",
            "status",
            "initialization_source",
            "current_venue",
            "rating",
            "statistics",
        )

    def get_phone(self, obj):
        return mask_phone(obj.phone)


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
