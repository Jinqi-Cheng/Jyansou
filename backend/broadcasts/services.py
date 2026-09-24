import uuid
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from broadcasts.models import BroadcastMessage
from matches.models import Match, MatchParticipant
from ratings.rules import RANK_ORDER


SEAT_ORDER = {
    MatchParticipant.Seat.EAST: 0,
    MatchParticipant.Seat.SOUTH: 1,
    MatchParticipant.Seat.WEST: 2,
    MatchParticipant.Seat.NORTH: 3,
}


def _format_chinese_time(value) -> str:
    return timezone.localtime(value).strftime("%Y年%m月%d日 %H时%M分")


def _format_duration(minutes: int) -> str:
    hours, remaining_minutes = divmod(max(0, minutes), 60)
    if hours:
        return f"{hours}小时{remaining_minutes:02d}分钟"
    return f"{remaining_minutes}分钟"


def _format_signed(value, decimal_places=0) -> str:
    if value is None:
        value = 0
    if decimal_places:
        rendered = f"{value:.{decimal_places}f}"
    else:
        rendered = str(int(value))
    if value > 0:
        return f"+{rendered}"
    return rendered


def _broadcast_target(venue):
    if not venue.wechat_bot_enabled:
        return ""
    return venue.wechat_broadcast_target


def enqueue_message(*, venue, event_type, deduplication_key, content, payload=None):
    target_group = _broadcast_target(venue)
    if not target_group:
        return None
    message, _ = BroadcastMessage.objects.get_or_create(
        deduplication_key=deduplication_key,
        defaults={
            "venue": venue,
            "event_type": event_type,
            "target_group": target_group,
            "content": content,
            "payload": payload or {},
        },
    )
    return message


def enqueue_check_in(visit):
    content = f"【{visit.player.player_id}】来了！"
    return enqueue_message(
        venue=visit.venue,
        event_type=BroadcastMessage.EventType.CHECK_IN,
        deduplication_key=f"venue-visit:{visit.pk}:check-in",
        content=content,
        payload={
            "visit_id": visit.pk,
            "player_id": visit.player.player_id,
            "checked_in_at": visit.checked_in_at.isoformat(),
        },
    )


def _local_day_bounds(value):
    local_date = timezone.localdate(value)
    current_tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(local_date, time.min), current_tz)
    return start, start + timedelta(days=1)


def _today_visit_minutes(visit):
    start, end = _local_day_bounds(visit.checked_out_at)
    visits = visit.venue.visits.filter(
        player=visit.player,
        checked_in_at__lt=end,
        checked_out_at__isnull=False,
        checked_out_at__gte=start,
        checked_out_at__lte=visit.checked_out_at,
    ).values_list("checked_in_at", "checked_out_at")
    total_seconds = 0
    for checked_in_at, checked_out_at in visits:
        effective_start = max(checked_in_at, start)
        effective_end = min(checked_out_at, end, visit.checked_out_at)
        total_seconds += max(0, int((effective_end - effective_start).total_seconds()))
    return total_seconds // 60


def _today_rating_changes(visit):
    start, end = _local_day_bounds(visit.checked_out_at)
    return MatchParticipant.objects.filter(
        player=visit.player,
        match__venue=visit.venue,
        match__status=Match.Status.COMPLETED,
        match__is_valid=True,
        match__completed_at__gte=start,
        match__completed_at__lt=end,
    ).aggregate(pt_change=Sum("pt_delta"), r_change=Sum("r_delta"))


def enqueue_check_out(visit):
    today_minutes = _today_visit_minutes(visit)
    changes = _today_rating_changes(visit)
    pt_change = changes["pt_change"] or 0
    r_change = changes["r_change"] or 0
    content = "\n".join(
        (
            f"【{visit.player.player_id}】离场！",
            f"今日到店时长：{_format_duration(today_minutes)}",
            f"r值变化：{_format_signed(r_change, 2)}",
            f"pt变化：{_format_signed(pt_change)}",
        )
    )
    return enqueue_message(
        venue=visit.venue,
        event_type=BroadcastMessage.EventType.CHECK_OUT,
        deduplication_key=f"venue-visit:{visit.pk}:check-out",
        content=content,
        payload={
            "visit_id": visit.pk,
            "player_id": visit.player.player_id,
            "duration_minutes": visit.duration_minutes,
            "today_visit_minutes": today_minutes,
            "today_r_change": str(r_change),
            "today_pt_change": pt_change,
        },
    )


def _recent_placements(player, limit=5):
    placements = list(
        MatchParticipant.objects.filter(
            player=player,
            match__status=Match.Status.COMPLETED,
            match__is_valid=True,
        )
        .order_by("-match__started_at", "-match_id")
        .values_list("rank", flat=True)[:limit]
    )
    placements.reverse()
    return placements


def enqueue_match_started(match):
    participants = sorted(
        match.participants.select_related("player__rating_profile").all(),
        key=lambda item: SEAT_ORDER[item.seat],
    )
    player_blocks = []
    payload_players = []
    for participant in participants:
        placements = _recent_placements(participant.player)
        placement_text = "-".join(str(item) for item in placements) or "暂无"
        current_rank = participant.player.rating_profile.current_rank
        player_blocks.append(
            "\n".join(
                (
                    f"{participant.get_seat_display()}："
                    f"{participant.player.player_id} · {current_rank}",
                    f"（近期顺位：{placement_text}）",
                )
            )
        )
        payload_players.append(
            {
                "seat": participant.seat,
                "player_id": participant.player.player_id,
                "current_rank": current_rank,
                "recent_placements": placements,
            }
        )
    return enqueue_message(
        venue=match.venue,
        event_type=BroadcastMessage.EventType.MATCH_STARTED,
        deduplication_key=f"match:{match.pk}:started",
        content="【对局开始】\n\n" + "\n\n".join(player_blocks),
        payload={"match_id": str(match.pk), "players": payload_players},
    )


def enqueue_match_ended(match):
    participants = sorted(
        match.participants.select_related("player").all(),
        key=lambda item: (item.rank or 99, SEAT_ORDER[item.seat]),
    )
    duration_minutes = max(
        0,
        int((match.completed_at - match.started_at).total_seconds()) // 60,
    )
    result_lines = []
    payload_players = []
    for participant in participants:
        result_lines.append(
            f"{participant.rank}位：{participant.player.player_id} · "
            f"{participant.final_score}点（{_format_signed(participant.pt_delta)}pt）"
        )
        payload_players.append(
            {
                "seat": participant.seat,
                "player_id": participant.player.player_id,
                "final_score": participant.final_score,
                "rank": participant.rank,
                "pt_delta": participant.pt_delta,
            }
        )
    return enqueue_message(
        venue=match.venue,
        event_type=BroadcastMessage.EventType.MATCH_ENDED,
        deduplication_key=f"match:{match.pk}:ended",
        content=(
            f"【对局结束】\n对局时长：{_format_duration(duration_minutes)}\n\n"
            + "\n\n".join(result_lines)
        ),
        payload={
            "match_id": str(match.pk),
            "duration_minutes": duration_minutes,
            "players": payload_players,
        },
    )


def enqueue_rank_promotions(match):
    promotions = []
    for participant in match.participants.select_related("player").all():
        if not participant.rank_before or not participant.rank_after:
            continue
        if RANK_ORDER.index(participant.rank_after) <= RANK_ORDER.index(
            participant.rank_before
        ):
            continue
        promotions.append(
            {
                "player_id": participant.player.player_id,
                "rank_before": participant.rank_before,
                "rank_after": participant.rank_after,
            }
        )
    if not promotions:
        return None
    lines = [_format_chinese_time(match.completed_at)]
    lines.extend(
        f"恭喜【{item['player_id']}】荣升{item['rank_after']}！"
        for item in promotions
    )
    return enqueue_message(
        venue=match.venue,
        event_type=BroadcastMessage.EventType.RANK_PROMOTION,
        deduplication_key=f"match:{match.pk}:rank-promotions",
        content="\n".join(lines),
        payload={"match_id": str(match.pk), "promotions": promotions},
    )


@transaction.atomic
def claim_next_message():
    now = timezone.now()
    message = (
        BroadcastMessage.objects.select_for_update()
        .filter(
            Q(status=BroadcastMessage.Status.PENDING)
            | Q(
                status=BroadcastMessage.Status.PROCESSING,
                leased_until__lte=now,
            ),
            available_at__lte=now,
        )
        .order_by("created_at")
        .first()
    )
    if message is None:
        return None
    message.status = BroadcastMessage.Status.PROCESSING
    message.attempts += 1
    message.lease_token = uuid.uuid4()
    message.leased_until = now + timedelta(seconds=settings.WECHAT_BOT_LEASE_SECONDS)
    message.save(
        update_fields=(
            "status",
            "attempts",
            "lease_token",
            "leased_until",
            "updated_at",
        )
    )
    return message


@transaction.atomic
def acknowledge_message(*, message_id, lease_token, success, error=""):
    message = BroadcastMessage.objects.select_for_update().filter(pk=message_id).first()
    if message is None:
        return None
    if message.status == BroadcastMessage.Status.SENT and success:
        return message
    if (
        message.status != BroadcastMessage.Status.PROCESSING
        or str(message.lease_token) != str(lease_token)
    ):
        return False

    now = timezone.now()
    message.lease_token = None
    message.leased_until = None
    if success:
        message.status = BroadcastMessage.Status.SENT
        message.sent_at = now
        message.last_error = ""
        update_fields = (
            "status",
            "sent_at",
            "last_error",
            "lease_token",
            "leased_until",
            "updated_at",
        )
    else:
        message.status = BroadcastMessage.Status.PENDING
        retry_seconds = min(300, 5 * (2 ** min(message.attempts - 1, 6)))
        message.available_at = now + timedelta(seconds=retry_seconds)
        message.last_error = error.strip()[:2000]
        update_fields = (
            "status",
            "available_at",
            "last_error",
            "lease_token",
            "leased_until",
            "updated_at",
        )
    message.save(update_fields=update_fields)
    return message
