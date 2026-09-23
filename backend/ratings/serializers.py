from django.db.models import Q
from rest_framework import serializers

from accounts.models import Player
from matches.models import Match, MatchParticipant
from ratings.models import PlayerStatistics, RatingProfile
from ratings.rules import RANK_ORDER, RANK_PROMOTION_REQUIREMENTS
from venues.serializers import VenueSerializer


def _venue_rank_for_player(player, rating):
    if not player.current_venue_id or not rating.is_initialized:
        return None

    try:
        rank_index = RANK_ORDER.index(rating.current_rank)
    except ValueError:
        return None

    higher_rating = Q(
        rating_profile__current_rank__in=RANK_ORDER[rank_index + 1 :]
    )
    same_rank = Q(rating_profile__current_rank=rating.current_rank)
    if rating.current_pt is None:
        higher_rating |= (
            same_rank
            & Q(rating_profile__current_pt__isnull=True)
            & Q(rating_profile__current_r__gt=rating.current_r)
        )
    else:
        higher_rating |= same_rank & Q(
            rating_profile__current_pt__gt=rating.current_pt
        )
        higher_rating |= (
            same_rank
            & Q(rating_profile__current_pt=rating.current_pt)
            & Q(rating_profile__current_r__gt=rating.current_r)
        )

    return (
        Player.objects.filter(
            current_venue_id=player.current_venue_id,
            status=Player.Status.ACTIVE,
            rating_profile__initialized_at__isnull=False,
        )
        .filter(higher_rating)
        .count()
        + 1
    )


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
        detailed_matches = (
            obj.first_count + obj.second_count + obj.third_count + obj.fourth_count
        )
        if not detailed_matches:
            return 0
        return round(count / detailed_matches, 4)

    def get_first_rate(self, obj):
        return self._rate(obj, obj.first_count)

    def get_second_rate(self, obj):
        return self._rate(obj, obj.second_count)

    def get_third_rate(self, obj):
        return self._rate(obj, obj.third_count)

    def get_fourth_rate(self, obj):
        return self._rate(obj, obj.fourth_count)


class PlayerRecordSummarySerializer(serializers.Serializer):
    def to_representation(self, player):
        statistics = player.statistics
        rating = player.rating_profile
        detailed_matches = (
            statistics.first_count
            + statistics.second_count
            + statistics.third_count
            + statistics.fourth_count
        )
        average_rank = None
        if detailed_matches:
            average_rank = round(
                (
                    statistics.first_count
                    + statistics.second_count * 2
                    + statistics.third_count * 3
                    + statistics.fourth_count * 4
                )
                / detailed_matches,
                2,
            )

        venue_rank = _venue_rank_for_player(player, rating)

        recent_placements = list(
            MatchParticipant.objects.filter(
                player=player,
                match__status=Match.Status.COMPLETED,
                match__is_valid=True,
                rank__isnull=False,
            )
            .select_related("match")
            .order_by("-match__started_at")[:10]
        )
        recent_placements.reverse()

        return {
            "player_id": player.player_id,
            "venue": (
                VenueSerializer(player.current_venue).data
                if player.current_venue_id
                else None
            ),
            "venue_rank": venue_rank,
            "rating": {
                **RatingProfileSerializer(rating).data,
                "promotion_required_pt": RANK_PROMOTION_REQUIREMENTS.get(
                    rating.current_rank
                ),
            },
            "statistics": PlayerStatisticsSerializer(statistics).data,
            "average_rank": average_rank,
            "recent_placements": [
                {
                    "match_id": str(participation.match_id),
                    "started_at": participation.match.started_at,
                    "rank": participation.rank,
                }
                for participation in recent_placements
            ],
        }
