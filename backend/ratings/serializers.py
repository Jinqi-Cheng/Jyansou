from rest_framework import serializers

from ratings.models import PlayerStatistics, RatingProfile


class RatingProfileSerializer(serializers.ModelSerializer):
    initialized = serializers.BooleanField(source="is_initialized", read_only=True)

    class Meta:
        model = RatingProfile
        fields = (
            "rating_system",
            "current_rank",
            "current_pt",
            "current_r",
            "initialized",
        )


class PlayerStatisticsSerializer(serializers.ModelSerializer):
    first_rate = serializers.SerializerMethodField()
    second_rate = serializers.SerializerMethodField()
    third_rate = serializers.SerializerMethodField()
    fourth_rate = serializers.SerializerMethodField()

    class Meta:
        model = PlayerStatistics
        fields = (
            "total_matches",
            "highest_score",
            "average_score",
            "first_count",
            "second_count",
            "third_count",
            "fourth_count",
            "first_rate",
            "second_rate",
            "third_rate",
            "fourth_rate",
        )

    def _rate(self, obj, count):
        if not obj.total_matches:
            return 0
        return round(count / obj.total_matches, 4)

    def get_first_rate(self, obj):
        return self._rate(obj, obj.first_count)

    def get_second_rate(self, obj):
        return self._rate(obj, obj.second_count)

    def get_third_rate(self, obj):
        return self._rate(obj, obj.third_count)

    def get_fourth_rate(self, obj):
        return self._rate(obj, obj.fourth_count)
