from rest_framework import serializers

from matches.models import Match, MatchParticipant
from matches.services import create_match, submit_scores
from venues.serializers import VenueSerializer


class MatchParticipantSerializer(serializers.ModelSerializer):
    player_id = serializers.CharField(source="player.player_id", read_only=True)
    seat_name = serializers.CharField(source="get_seat_display", read_only=True)

    class Meta:
        model = MatchParticipant
        fields = (
            "player_id",
            "seat",
            "seat_name",
            "final_score",
            "rank",
            "pt_delta",
            "r_delta",
        )


class MatchSerializer(serializers.ModelSerializer):
    venue = VenueSerializer(read_only=True)
    created_by = serializers.CharField(source="created_by.player_id", read_only=True)
    participants = MatchParticipantSerializer(many=True, read_only=True)
    rating_calculation_status = serializers.SerializerMethodField()
    score_submitted_by = serializers.CharField(
        source="score_submitted_by.player_id", read_only=True
    )

    class Meta:
        model = Match
        fields = (
            "id",
            "venue",
            "status",
            "created_by",
            "automatic_seating",
            "ruleset_code",
            "ruleset_version",
            "started_at",
            "completed_at",
            "is_valid",
            "score_submitted_by",
            "score_submitted_at",
            "participants",
            "rating_calculation_status",
        )

    def get_rating_calculation_status(self, obj):
        if obj.status != Match.Status.COMPLETED:
            return "NOT_APPLICABLE"
        if obj.is_valid is False:
            return "INVALIDATED"
        if any(
            participant.r_delta is None
            or (
                participant.pt_delta is None
                and participant.rank_before != "天凤位"
            )
            for participant in obj.participants.all()
        ):
            return "PENDING_RULESET"
        return "COMPLETED"


class MatchRecordSerializer(serializers.ModelSerializer):
    venue = VenueSerializer(read_only=True)
    participants = serializers.SerializerMethodField()

    class Meta:
        model = Match
        fields = (
            "id",
            "venue",
            "started_at",
            "completed_at",
            "participants",
        )

    def get_participants(self, obj):
        participants = sorted(
            obj.participants.all(),
            key=lambda item: item.rank if item.rank is not None else 99,
        )
        return MatchParticipantSerializer(participants, many=True).data


class MatchCreateSerializer(serializers.Serializer):
    players = serializers.ListField(
        child=serializers.CharField(max_length=16),
        min_length=4,
        max_length=4,
    )
    automatic_seating = serializers.BooleanField(default=True)
    seats = serializers.DictField(
        child=serializers.ChoiceField(choices=MatchParticipant.Seat.choices),
        required=False,
    )

    def validate(self, attrs):
        players = attrs["players"]
        if len(set(players)) != 4:
            raise serializers.ValidationError(
                {"players": "四名玩家不能重复。"}
            )
        if not attrs["automatic_seating"] and "seats" not in attrs:
            raise serializers.ValidationError(
                {"seats": "关闭自动摸风后必须指定四名玩家的座位。"}
            )
        return attrs

    def create(self, validated_data):
        return create_match(
            creator=self.context["request"].user,
            player_ids=validated_data["players"],
            automatic_seating=validated_data["automatic_seating"],
            seats=validated_data.get("seats"),
        )


class ScoreSubmissionSerializer(serializers.Serializer):
    scores = serializers.DictField(child=serializers.IntegerField())

    def save(self, **kwargs):
        return submit_scores(
            match_id=self.context["match_id"],
            submitted_by=self.context["request"].user,
            scores=self.validated_data["scores"],
        )
