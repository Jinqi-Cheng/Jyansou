import random
from decimal import Decimal

from django.db import transaction
from django.db.models import Avg, Count, Max, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Player
from audit.models import AuditLog
from matches.models import Match, MatchParticipant
from ratings.models import PlayerStatistics
from venues.models import Venue, VenueVisit


def _ensure_player_can_play(player):
    if player.status != Player.Status.ACTIVE:
        raise ValidationError("只有状态正常的玩家可以参加对局。")
    if not player.current_venue_id:
        raise ValidationError("玩家尚未选择当前雀庄。")
    if not VenueVisit.objects.filter(
        player=player,
        venue_id=player.current_venue_id,
        checked_out_at__isnull=True,
    ).exists():
        raise ValidationError(f"玩家 {player.player_id} 尚未在当前雀庄入场。")
    if player.current_venue.status != Venue.Status.ACTIVE:
        raise ValidationError("当前雀庄已停用。")


@transaction.atomic
def create_match(*, creator, player_ids, automatic_seating, seats=None):
    locked_creator = (
        Player.objects.select_for_update()
        .select_related("current_venue")
        .get(pk=creator.pk)
    )
    _ensure_player_can_play(locked_creator)

    if len(player_ids) != 4 or len(set(player_ids)) != 4:
        raise ValidationError("必须选择四名不重复的玩家。")
    if locked_creator.player_id not in player_ids:
        raise ValidationError("开桌人必须是本场四名玩家之一。")

    players = list(
        Player.objects.select_for_update()
        .select_related("current_venue")
        .filter(player_id__in=player_ids)
    )
    if len(players) != 4:
        raise ValidationError("部分玩家 ID 不存在。")

    for player in players:
        _ensure_player_can_play(player)
        if player.current_venue_id != locked_creator.current_venue_id:
            raise ValidationError("只能选择当前雀庄相同的玩家。")

    busy_player_ids = set(
        MatchParticipant.objects.filter(
            player__in=players,
            match__status=Match.Status.IN_PROGRESS,
        ).values_list("player__player_id", flat=True)
    )
    if busy_player_ids:
        raise ValidationError(
            f"以下玩家已有进行中的对局：{', '.join(sorted(busy_player_ids))}"
        )

    if automatic_seating:
        assigned_seats = dict(
            zip(
                player_ids,
                random.sample(list(MatchParticipant.Seat.values), 4),
            )
        )
    else:
        seats = seats or {}
        if set(seats) != set(player_ids):
            raise ValidationError("手动选座时必须为四名玩家分别指定座位。")
        if set(seats.values()) != set(MatchParticipant.Seat.values):
            raise ValidationError("东、南、西、北四个座位必须各使用一次。")
        assigned_seats = seats

    player_by_id = {player.player_id: player for player in players}
    match = Match.objects.create(
        venue=locked_creator.current_venue,
        created_by=locked_creator,
        automatic_seating=automatic_seating,
    )
    MatchParticipant.objects.bulk_create(
        [
            MatchParticipant(
                match=match,
                player=player_by_id[player_id],
                seat=assigned_seats[player_id],
            )
            for player_id in player_ids
        ]
    )
    AuditLog.objects.create(
        venue=match.venue,
        player=locked_creator,
        match=match,
        action=AuditLog.Action.CREATE,
        object_type=match._meta.label,
        object_id=str(match.pk),
        changes={
            "players": player_ids,
            "automatic_seating": automatic_seating,
        },
    )
    return Match.objects.prefetch_related("participants__player").get(pk=match.pk)


def rebuild_player_statistics(player):
    participations = MatchParticipant.objects.filter(
        player=player,
        match__status=Match.Status.COMPLETED,
    )
    values = participations.aggregate(
        total_matches=Count("id"),
        highest_score=Max("final_score"),
        average_score=Avg("final_score"),
        first_count=Count("id", filter=Q(rank=1)),
        second_count=Count("id", filter=Q(rank=2)),
        third_count=Count("id", filter=Q(rank=3)),
        fourth_count=Count("id", filter=Q(rank=4)),
    )
    average = values["average_score"]
    if average is not None:
        average = Decimal(str(average)).quantize(Decimal("0.01"))
    PlayerStatistics.objects.update_or_create(
        player=player,
        defaults={
            "total_matches": values["total_matches"],
            "highest_score": values["highest_score"],
            "average_score": average,
            "first_count": values["first_count"],
            "second_count": values["second_count"],
            "third_count": values["third_count"],
            "fourth_count": values["fourth_count"],
        },
    )


@transaction.atomic
def submit_scores(*, match_id, submitted_by, scores):
    try:
        match = Match.objects.select_for_update().get(pk=match_id)
    except (Match.DoesNotExist, ValueError) as exc:
        raise ValidationError("对局不存在。") from exc

    if match.status != Match.Status.IN_PROGRESS:
        raise ValidationError("只有进行中的对局可以提交结果。")

    participants = list(
        MatchParticipant.objects.select_for_update()
        .select_related("player")
        .filter(match=match)
    )
    participant_by_id = {
        participant.player.player_id: participant for participant in participants
    }
    if submitted_by.player_id not in participant_by_id:
        raise ValidationError("只有本场四名玩家可以提交结果。")
    if set(scores) != set(participant_by_id):
        raise ValidationError("必须提交本场四名玩家的全部得分。")
    if sum(scores.values()) != 100_000:
        raise ValidationError("四名玩家的最终得分之和必须等于 100000。")
    if len(set(scores.values())) != 4:
        raise ValidationError("同分顺位规则尚未确定，暂时不能结算同分对局。")

    ranked_player_ids = sorted(scores, key=scores.get, reverse=True)
    rank_by_player_id = {
        player_id: rank
        for rank, player_id in enumerate(ranked_player_ids, start=1)
    }
    updated_at = timezone.now()
    for player_id, participant in participant_by_id.items():
        participant.final_score = scores[player_id]
        participant.rank = rank_by_player_id[player_id]
        participant.updated_at = updated_at
    MatchParticipant.objects.bulk_update(
        participants,
        fields=("final_score", "rank", "updated_at"),
    )

    match.status = Match.Status.COMPLETED
    match.completed_at = timezone.now()
    match.save(update_fields=("status", "completed_at", "updated_at"))

    for participant in participants:
        rebuild_player_statistics(participant.player)

    AuditLog.objects.create(
        venue=match.venue,
        player=submitted_by,
        match=match,
        action=AuditLog.Action.COMPLETE_MATCH,
        object_type=match._meta.label,
        object_id=str(match.pk),
        changes={"scores": scores},
    )

    return Match.objects.prefetch_related("participants__player").get(pk=match.pk)
