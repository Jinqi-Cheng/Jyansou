from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Player
from ratings.models import RatingProfile, RatingTransaction
from ratings.rules import (
    NEW_PLAYER_PT,
    NEW_PLAYER_R,
    NEW_PLAYER_R_CALCULATION_MATCHES,
    NEW_PLAYER_RANK,
    RULESET_IDENTIFIER,
)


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
    profile.r_calculation_matches = NEW_PLAYER_R_CALCULATION_MATCHES
    profile.initialized_at = initialized_at
    profile.save(
        update_fields=(
            "initial_rank",
            "initial_pt",
            "initial_r",
            "current_rank",
            "current_pt",
            "current_r",
            "r_calculation_matches",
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
