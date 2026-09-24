import random
from decimal import Decimal, ROUND_HALF_UP

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Max, Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Player
from audit.models import AuditLog
from matches.models import Match, MatchParticipant
from ratings.models import PlayerStatistics, RatingProfile, RatingTransaction
from ratings.rules import (
    RANK_BASE_R_CHANGE,
    RANK_FOURTH_PT,
    RANK_INITIAL_PT,
    RANK_ORDER,
    RANK_PROMOTION_REQUIREMENTS,
    RULESET_IDENTIFIER,
)
from venues.models import Venue, VenueVisit


SEAT_PRIORITY = {
    MatchParticipant.Seat.EAST: 0,
    MatchParticipant.Seat.SOUTH: 1,
    MatchParticipant.Seat.WEST: 2,
    MatchParticipant.Seat.NORTH: 3,
}


class MatchAlreadyCompleted(ValidationError):
    default_code = "match_already_completed"
    default_detail = "该对局分数已被提交。"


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
    locked_creator = Player.objects.select_for_update().get(pk=creator.pk)
    if locked_creator.current_venue_id:
        locked_creator.current_venue = Venue.objects.select_for_update().get(
            pk=locked_creator.current_venue_id
        )
    _ensure_player_can_play(locked_creator)

    if len(player_ids) != 4 or len(set(player_ids)) != 4:
        raise ValidationError("必须选择四名不重复的玩家。")
    if (
        locked_creator.player_id not in player_ids
        and MatchParticipant.objects.filter(
            player=locked_creator,
            is_active=True,
        ).exists()
    ):
        raise ValidationError("开桌人正在其他对局中，不能替其他玩家开桌。")
    players = list(
        Player.objects.select_for_update()
        .prefetch_related("current_venue")
        .filter(player_id__in=player_ids)
    )
    if len(players) != 4:
        raise ValidationError("部分玩家 ID 不存在。")

    for player in players:
        try:
            _ensure_player_can_play(player)
        except ValidationError as exc:
            raise ValidationError(
                f"玩家 {player.player_id} 当前不可用：{exc.detail[0]}"
            ) from exc
        if player.current_venue_id != locked_creator.current_venue_id:
            raise ValidationError(
                f"玩家 {player.player_id} 不属于开桌人的当前雀庄。"
            )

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
    try:
        with transaction.atomic():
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
    except IntegrityError as exc:
        just_became_busy = sorted(
            MatchParticipant.objects.filter(
                player__in=players,
                is_active=True,
            ).values_list("player__player_id", flat=True)
        )
        unavailable = "、".join(just_became_busy) or "所选玩家"
        raise ValidationError(
            f"玩家 {unavailable} 刚刚加入了其他对局，请刷新后重试。"
        ) from exc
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
    result = Match.objects.prefetch_related("participants__player").get(pk=match.pk)
    from broadcasts.services import enqueue_match_started

    enqueue_match_started(result)
    return result


def rebuild_player_statistics(player):
    participations = MatchParticipant.objects.filter(
        player=player,
        match__status=Match.Status.COMPLETED,
        match__is_valid=True,
    )
    values = participations.aggregate(
        total_matches=Count("id"),
        highest_score=Max("final_score"),
        average_score=Avg("final_score"),
        score_sum=Sum("final_score"),
        first_count=Count("id", filter=Q(rank=1)),
        second_count=Count("id", filter=Q(rank=2)),
        third_count=Count("id", filter=Q(rank=3)),
        fourth_count=Count("id", filter=Q(rank=4)),
    )
    statistics, _ = PlayerStatistics.objects.get_or_create(player=player)
    system_matches = values["total_matches"]
    statistics.total_matches = statistics.historical_matches + system_matches

    highest_scores = [
        value
        for value in (
            statistics.historical_highest_score,
            values["highest_score"],
        )
        if value is not None
    ]
    statistics.highest_score = max(highest_scores) if highest_scores else None

    known_score_total = Decimal("0")
    known_score_matches = 0
    if (
        statistics.historical_matches
        and statistics.historical_average_score is not None
    ):
        known_score_total += (
            statistics.historical_average_score * statistics.historical_matches
        )
        known_score_matches += statistics.historical_matches
    if system_matches:
        known_score_total += Decimal(values["score_sum"] or 0)
        known_score_matches += system_matches
    statistics.average_score = (
        (known_score_total / known_score_matches).quantize(Decimal("0.01"))
        if known_score_matches
        else None
    )
    statistics.first_count = (
        statistics.historical_first_count + values["first_count"]
    )
    statistics.second_count = (
        statistics.historical_second_count + values["second_count"]
    )
    statistics.third_count = (
        statistics.historical_third_count + values["third_count"]
    )
    statistics.fourth_count = (
        statistics.historical_fourth_count + values["fourth_count"]
    )
    statistics.save(
        update_fields=(
            "total_matches",
            "highest_score",
            "average_score",
            "first_count",
            "second_count",
            "third_count",
            "fourth_count",
            "updated_at",
        )
    )


def _round_to_nearest_five(value):
    return int(
        (Decimal(value) / Decimal("5")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
        * Decimal("5")
    )


def _calculate_pt_delta(*, rank, placement, opponent_average_r):
    if rank == "天凤位":
        return None
    if placement == 3:
        return 0
    if placement == 4:
        return RANK_FOURTH_PT[rank]
    difficulty = (opponent_average_r - Decimal("1500")) / Decimal("500")
    difficulty = max(Decimal("0"), min(Decimal("1"), difficulty))
    base = Decimal("30") if placement == 1 else Decimal("15")
    bonus = Decimal("60") if placement == 1 else Decimal("30")
    return _round_to_nearest_five(base + bonus * difficulty)


def _apply_pt_change(*, rank, pt, delta):
    if rank == "天凤位":
        return rank, None
    next_pt = pt + delta
    rank_index = RANK_ORDER.index(rank)
    promotion_requirement = RANK_PROMOTION_REQUIREMENTS[rank]
    if next_pt >= promotion_requirement:
        next_rank = RANK_ORDER[rank_index + 1]
        return next_rank, RANK_INITIAL_PT[next_rank]
    if next_pt < 0:
        lowest_protected_index = RANK_ORDER.index("3级")
        next_rank = RANK_ORDER[max(lowest_protected_index, rank_index - 1)]
        return next_rank, RANK_INITIAL_PT[next_rank]
    return rank, next_pt


def _calculate_r_change(*, rank, current_r, total_matches, table_average_r):
    k = max(
        Decimal("0.2"),
        Decimal("1") - Decimal("0.002") * Decimal(total_matches),
    )
    opponent_adjustment = (table_average_r - current_r) / Decimal("40")
    delta = k * (Decimal(RANK_BASE_R_CHANGE[rank]) + opponent_adjustment)
    delta = delta.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    next_r = (current_r + delta).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return k, opponent_adjustment, delta, next_r


def _settlement_for_participant(*, participant, profile, snapshots, rank):
    player_id = participant.player.player_id
    snapshot = snapshots[player_id]
    opponents = [
        item["r"] for other_id, item in snapshots.items() if other_id != player_id
    ]
    opponent_average_r = sum(opponents, Decimal("0")) / Decimal("3")
    table_average_r = max(
        Decimal("1500"),
        sum(item["r"] for item in snapshots.values()) / Decimal("4"),
    )
    pt_delta = _calculate_pt_delta(
        rank=snapshot["rank"],
        placement=rank,
        opponent_average_r=opponent_average_r,
    )
    rank_after, pt_after = _apply_pt_change(
        rank=snapshot["rank"],
        pt=snapshot["pt"],
        delta=pt_delta,
    )
    k, opponent_adjustment, r_delta, r_after = _calculate_r_change(
        rank=rank,
        current_r=snapshot["r"],
        total_matches=snapshot["total_matches"],
        table_average_r=table_average_r,
    )
    return {
        "rank_after": rank_after,
        "pt_after": pt_after,
        "pt_delta": pt_delta,
        "r_after": r_after,
        "r_delta": r_delta,
        "total_matches_after": snapshot["total_matches"] + 1,
        "details": {
            "opponent_average_r": str(opponent_average_r.quantize(Decimal("0.01"))),
            "table_average_r": str(table_average_r.quantize(Decimal("0.01"))),
            "r_k": str(k),
            "r_opponent_adjustment": str(
                opponent_adjustment.quantize(Decimal("0.0001"))
            ),
        },
    }


def _rank_by_player_id(participants, scores):
    participant_by_id = {
        participant.player.player_id: participant for participant in participants
    }
    ranked_player_ids = sorted(
        scores,
        key=lambda player_id: (
            -scores[player_id],
            SEAT_PRIORITY[participant_by_id[player_id].seat],
        ),
    )
    return {
        player_id: rank
        for rank, player_id in enumerate(ranked_player_ids, start=1)
    }


def _apply_match_settlement(
    *,
    match,
    participants,
    profile_by_player_id,
    total_matches_by_player_id,
    scores,
    updated_at,
):
    participant_by_id = {
        participant.player.player_id: participant for participant in participants
    }
    rank_by_player_id = _rank_by_player_id(participants, scores)
    snapshots = {
        player_id: {
            "rank": profile.current_rank,
            "pt": profile.current_pt,
            "r": profile.current_r,
            "total_matches": total_matches_by_player_id[player_id],
        }
        for player_id, profile in profile_by_player_id.items()
        if player_id in participant_by_id
    }
    if len(snapshots) != 4:
        raise ValidationError("本场存在缺失段位资料的玩家，无法结算。")

    for player_id, participant in participant_by_id.items():
        profile = profile_by_player_id[player_id]
        placement = rank_by_player_id[player_id]
        result = _settlement_for_participant(
            participant=participant,
            profile=profile,
            snapshots=snapshots,
            rank=placement,
        )
        participant.final_score = scores[player_id]
        participant.rank = placement
        participant.pt_delta = result["pt_delta"]
        participant.r_delta = result["r_delta"]
        participant.rank_before = snapshots[player_id]["rank"]
        participant.pt_before = snapshots[player_id]["pt"]
        participant.r_before = snapshots[player_id]["r"]
        participant.total_matches_before = snapshots[player_id]["total_matches"]
        participant.rank_after = result["rank_after"]
        participant.pt_after = result["pt_after"]
        participant.r_after = result["r_after"]
        participant.total_matches_after = result["total_matches_after"]
        participant.calculation_details = result["details"]
        participant.is_active = False
        participant.updated_at = updated_at

        profile.current_rank = result["rank_after"]
        profile.current_pt = result["pt_after"]
        profile.current_r = result["r_after"]
        profile.save(
            update_fields=(
                "current_rank",
                "current_pt",
                "current_r",
                "updated_at",
            )
        )
        total_matches_by_player_id[player_id] = result["total_matches_after"]
        RatingTransaction.objects.create(
            player=participant.player,
            match=match,
            event_type=RatingTransaction.EventType.MATCH_SETTLEMENT,
            ruleset_version=RULESET_IDENTIFIER,
            rank_before=snapshots[player_id]["rank"],
            pt_before=snapshots[player_id]["pt"],
            r_before=snapshots[player_id]["r"],
            pt_delta=result["pt_delta"],
            r_delta=result["r_delta"],
            rank_after=result["rank_after"],
            pt_after=result["pt_after"],
            r_after=result["r_after"],
            note=f"{participant.get_seat_display()}家 · 第 {placement} 位",
        )
    MatchParticipant.objects.bulk_update(
        participants,
        fields=(
            "final_score",
            "rank",
            "pt_delta",
            "r_delta",
            "rank_before",
            "pt_before",
            "r_before",
            "total_matches_before",
            "rank_after",
            "pt_after",
            "r_after",
            "total_matches_after",
            "calculation_details",
            "is_active",
            "updated_at",
        ),
    )
    return rank_by_player_id


@transaction.atomic
def submit_scores(*, match_id, submitted_by, scores):
    try:
        match = Match.objects.select_for_update().get(pk=match_id)
    except (Match.DoesNotExist, ValueError) as exc:
        raise ValidationError("对局不存在。") from exc

    if match.status == Match.Status.COMPLETED:
        raise MatchAlreadyCompleted()
    if match.status != Match.Status.IN_PROGRESS:
        raise ValidationError("该对局已经取消，不能提交结果。")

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
    if any(score % 100 != 0 for score in scores.values()):
        raise ValidationError("四名玩家的最终得分必须是 100 的整数倍。")

    claimed = Match.objects.filter(
        pk=match.pk,
        status=Match.Status.IN_PROGRESS,
    ).update(status=Match.Status.COMPLETED)
    if claimed != 1:
        raise MatchAlreadyCompleted()

    profiles = list(
        RatingProfile.objects.select_for_update()
        .select_related("player")
        .filter(player__in=[participant.player for participant in participants])
        .order_by("player_id")
    )
    profile_by_player_id = {profile.player.player_id: profile for profile in profiles}
    if len(profile_by_player_id) != 4 or any(
        not profile.is_initialized for profile in profiles
    ):
        raise ValidationError("本场存在尚未完成段位初始化的玩家，无法结算。")

    statistics = list(
        PlayerStatistics.objects.select_for_update()
        .select_related("player")
        .filter(player__in=[participant.player for participant in participants])
        .order_by("player_id")
    )
    total_matches_by_player_id = {
        item.player.player_id: item.total_matches for item in statistics
    }
    if len(total_matches_by_player_id) != 4:
        raise ValidationError("本场存在缺失统计资料的玩家，无法结算。")

    updated_at = timezone.now()
    rank_by_player_id = _apply_match_settlement(
        match=match,
        participants=participants,
        profile_by_player_id=profile_by_player_id,
        total_matches_by_player_id=total_matches_by_player_id,
        scores=scores,
        updated_at=updated_at,
    )

    match.status = Match.Status.COMPLETED
    match.completed_at = updated_at
    match.is_valid = True
    match.score_submitted_by = submitted_by
    match.score_submitted_at = updated_at
    match.save(
        update_fields=(
            "status",
            "completed_at",
            "is_valid",
            "score_submitted_by",
            "score_submitted_at",
            "updated_at",
        )
    )

    for participant in participants:
        rebuild_player_statistics(participant.player)

    AuditLog.objects.create(
        venue=match.venue,
        player=submitted_by,
        match=match,
        action=AuditLog.Action.COMPLETE_MATCH,
        object_type=match._meta.label,
        object_id=str(match.pk),
        changes={
            "scores": scores,
            "ranks": rank_by_player_id,
            "score_submitted_by": submitted_by.player_id,
        },
    )
    result = Match.objects.prefetch_related("participants__player").get(pk=match.pk)
    from broadcasts.services import enqueue_match_ended, enqueue_rank_promotions

    enqueue_match_ended(result)
    enqueue_rank_promotions(result)
    return result


def _apply_manual_correction(transaction_record, profile_by_database_id):
    profile = profile_by_database_id.get(transaction_record.player_id)
    if profile is None:
        return
    profile.current_rank = transaction_record.rank_after
    profile.current_pt = transaction_record.pt_after
    profile.current_r = transaction_record.r_after
    profile.save(
        update_fields=("current_rank", "current_pt", "current_r", "updated_at")
    )


def _recalculate_all_ratings_and_statistics():
    profiles = list(
        RatingProfile.objects.select_for_update()
        .select_related("player")
        .prefetch_related("player__statistics")
        .order_by("player_id")
    )
    profile_by_database_id = {profile.player_id: profile for profile in profiles}
    profile_by_player_id = {
        profile.player.player_id: profile
        for profile in profiles
        if profile.is_initialized
    }
    for profile in profiles:
        if not profile.is_initialized:
            continue
        profile.current_rank = profile.initial_rank
        profile.current_pt = profile.initial_pt
        profile.current_r = profile.initial_r
        profile.save(
            update_fields=(
                "current_rank",
                "current_pt",
                "current_r",
                "updated_at",
            )
        )

    total_matches_by_player_id = {
        profile.player.player_id: profile.player.statistics.historical_matches
        for profile in profiles
        if profile.is_initialized
    }

    manual_corrections = list(
        RatingTransaction.objects.filter(
            event_type=RatingTransaction.EventType.MANUAL_CORRECTION,
        ).select_related("player")
    )
    RatingTransaction.objects.filter(
        event_type=RatingTransaction.EventType.MATCH_SETTLEMENT,
    ).delete()

    valid_matches = list(
        Match.objects.select_for_update()
        .filter(status=Match.Status.COMPLETED, is_valid=True)
        .prefetch_related("participants__player")
        .order_by("completed_at", "started_at", "pk")
    )
    events = [
        (match.completed_at or match.started_at, 0, "match", match)
        for match in valid_matches
    ]
    events.extend(
        (record.created_at, 1, "manual", record)
        for record in manual_corrections
    )
    events.sort(key=lambda event: (event[0], event[1], str(event[3].pk)))

    for event_time, _, event_type, event in events:
        if event_type == "manual":
            _apply_manual_correction(event, profile_by_database_id)
            continue
        participants = list(event.participants.all())
        if len(participants) != 4 or any(
            participant.final_score is None for participant in participants
        ):
            raise ValidationError(f"对局 {event.pk} 的原始成绩不完整，无法重算。")
        participant_ids = {participant.player.player_id for participant in participants}
        if not participant_ids.issubset(profile_by_player_id):
            raise ValidationError(f"对局 {event.pk} 存在未初始化玩家，无法重算。")
        scores = {
            participant.player.player_id: participant.final_score
            for participant in participants
        }
        _apply_match_settlement(
            match=event,
            participants=participants,
            profile_by_player_id=profile_by_player_id,
            total_matches_by_player_id=total_matches_by_player_id,
            scores=scores,
            updated_at=event_time,
        )

    for profile in profiles:
        rebuild_player_statistics(profile.player)


@transaction.atomic
def invalidate_completed_match(*, match_id, invalidated_by, reason):
    reason = reason.strip()
    if not reason:
        raise ValidationError("请填写将该对局设为无效的原因。")
    # Serialize match creation against a platform-wide replay. create_match locks
    # the creator and its selected venue; locking all venues here prevents a new
    # table from starting between the active-match check and the replay.
    list(
        Venue.objects.select_for_update()
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    if Match.objects.filter(status=Match.Status.IN_PROGRESS).exists():
        raise ValidationError(
            "全平台存在进行中对局，请先完成结算或取消后再设为无效。"
        )
    try:
        match = Match.objects.select_for_update().select_related("venue").get(
            pk=match_id
        )
    except (Match.DoesNotExist, ValueError) as exc:
        raise ValidationError("对局不存在。") from exc
    if match.status != Match.Status.COMPLETED or match.is_valid is not True:
        raise ValidationError("只有有效的已结束对局可以设为无效。")

    invalidated_at = timezone.now()
    match.is_valid = False
    match.invalidated_at = invalidated_at
    match.invalidated_by = invalidated_by
    match.invalid_reason = reason
    match.save(
        update_fields=(
            "is_valid",
            "invalidated_at",
            "invalidated_by",
            "invalid_reason",
            "updated_at",
        )
    )
    _recalculate_all_ratings_and_statistics()
    AuditLog.objects.create(
        actor=invalidated_by,
        venue=match.venue,
        player=match.created_by,
        match=match,
        action=AuditLog.Action.INVALIDATE_MATCH,
        object_type=match._meta.label,
        object_id=str(match.pk),
        changes={
            "is_valid": {"old": True, "new": False},
            "invalid_reason": reason,
            "invalidated_at": invalidated_at.isoformat(),
        },
    )
    return match
