from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Player
from ratings.models import RatingProfile, RatingTransaction
from ratings.rules import (
    NEW_PLAYER_PT,
    NEW_PLAYER_R,
    NEW_PLAYER_RANK,
    RULESET_IDENTIFIER,
    RANK_ORDER,
)


FORTUNE_PRIOR_MATCHES = 10


def _venue_rating_key(player: Player):
    profile = player.rating_profile
    return (
        RANK_ORDER.index(profile.current_rank),
        profile.current_pt if profile.current_pt is not None else -1,
        profile.current_r,
    )


def build_venue_ranking(
    player: Player,
    *,
    current_player: Player | None = None,
) -> list[dict]:
    if not player.current_venue_id:
        return []

    players = list(
        Player.objects.filter(
            current_venue_id=player.current_venue_id,
            status=Player.Status.ACTIVE,
            rating_profile__initialized_at__isnull=False,
        ).select_related("rating_profile")
    )
    players.sort(key=lambda item: item.player_id.lower())
    players.sort(key=_venue_rating_key, reverse=True)

    result = []
    previous_key = None
    current_rank = 0
    for index, ranked_player in enumerate(players, start=1):
        rating_key = _venue_rating_key(ranked_player)
        if rating_key != previous_key:
            current_rank = index
            previous_key = rating_key
        profile = ranked_player.rating_profile
        result.append(
            {
                "venue_rank": current_rank,
                "player_id": ranked_player.player_id,
                "current_rank": profile.current_rank,
                "current_pt": profile.current_pt,
                "current_r": profile.current_r,
                "is_current_player": bool(
                    current_player and ranked_player.pk == current_player.pk
                ),
            }
        )
    return result


def build_fortune_ranking(player: Player) -> list[dict]:
    from matches.models import Match, MatchParticipant

    own_participations = list(
        MatchParticipant.objects.filter(
            player=player,
            match__status=Match.Status.COMPLETED,
            match__is_valid=True,
            rank__isnull=False,
        ).values_list("match_id", "rank")
    )
    own_rank_by_match = dict(own_participations)
    if not own_rank_by_match:
        return []

    opponents = MatchParticipant.objects.filter(
        match_id__in=own_rank_by_match,
        player__status=Player.Status.ACTIVE,
        rank__isnull=False,
    ).exclude(player=player).select_related("player")

    aggregates: dict[int, dict] = {}
    for participation in opponents:
        own_rank = own_rank_by_match[participation.match_id]
        item = aggregates.setdefault(
            participation.player_id,
            {
                "player_id": participation.player.player_id,
                "encounters": 0,
                "wins": 0,
                "own_rank_total": 0,
                "opponent_rank_total": 0,
            },
        )
        item["encounters"] += 1
        item["wins"] += int(own_rank < participation.rank)
        item["own_rank_total"] += own_rank
        item["opponent_rank_total"] += participation.rank

    result = []
    for item in aggregates.values():
        encounters = item["encounters"]
        wins = item["wins"]
        losses = encounters - wins
        fortune_value = (
            Decimal(100)
            * Decimal(wins - losses)
            / Decimal(encounters + FORTUNE_PRIOR_MATCHES)
        ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        result.append(
            {
                "player_id": item["player_id"],
                "fortune_value": float(fortune_value),
                "encounters": encounters,
                "win_rate": round(wins / encounters, 4),
                "opponent_average_rank": round(
                    item["opponent_rank_total"] / encounters,
                    2,
                ),
                "own_average_rank": round(item["own_rank_total"] / encounters, 2),
            }
        )

    result.sort(
        key=lambda item: (
            -item["fortune_value"],
            -item["encounters"],
            item["player_id"].lower(),
        )
    )
    return result


@transaction.atomic
def initialize_player_with_defaults(player: Player) -> Player:
    locked_player = Player.objects.select_for_update().get(pk=player.pk)
    profile = RatingProfile.objects.select_for_update().get(player=locked_player)

    if profile.is_initialized:
        raise ValidationError("该玩家的初始段位已经设置，不能改回新玩家默认值。")

    initialized_at = timezone.now()
    profile.initial_rank = NEW_PLAYER_RANK
    profile.initial_pt = NEW_PLAYER_PT
    profile.initial_r = NEW_PLAYER_R
    profile.current_rank = NEW_PLAYER_RANK
    profile.current_pt = NEW_PLAYER_PT
    profile.current_r = NEW_PLAYER_R
    profile.initialized_at = initialized_at
    profile.save(
        update_fields=(
            "initial_rank",
            "initial_pt",
            "initial_r",
            "current_rank",
            "current_pt",
            "current_r",
            "initialized_at",
            "updated_at",
        )
    )

    locked_player.status = Player.Status.ACTIVE
    locked_player.initialization_source = Player.InitializationSource.NEW_PLAYER_DEFAULT
    locked_player.save(
        update_fields=("status", "initialization_source", "updated_at")
    )

    RatingTransaction.objects.create(
        player=locked_player,
        event_type=RatingTransaction.EventType.INITIAL_DEFAULT,
        ruleset_version=RULESET_IDENTIFIER,
        rank_after=NEW_PLAYER_RANK,
        pt_after=NEW_PLAYER_PT,
        r_after=NEW_PLAYER_R,
        note="采用谷喵雀庄助手 v1.0 新玩家默认值",
    )
    return locked_player
