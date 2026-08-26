from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from accounts.models import (
    LegacyPlayerRecord,
    Player,
    PlayerAccessToken,
    WeChatIdentity,
    WeChatRegistrationSession,
)
from audit.models import AuditLog
from ratings.models import PlayerStatistics, RatingProfile, RatingTransaction
from ratings.rules import RULESET_IDENTIFIER
from ratings.services import initialize_player_with_defaults


class RegistrationSessionInvalid(APIException):
    status_code = 400
    default_detail = "登录状态已失效，请重新进行微信登录。"
    default_code = "registration_session_invalid"


def _registration_error(message):
    raise RegistrationSessionInvalid(message)


def _validate_new_player_identity(*, player_id, phone, current_player=None):
    normalized_player_id = player_id.strip()
    player_conflicts = Player.objects.filter(player_id__iexact=normalized_player_id)
    phone_conflicts = Player.objects.filter(phone=phone)
    if current_player is not None:
        player_conflicts = player_conflicts.exclude(pk=current_player.pk)
        phone_conflicts = phone_conflicts.exclude(pk=current_player.pk)

    if player_conflicts.exists():
        raise ValidationError({"player_id": "这个玩家 ID 已被使用，请换一个。"})
    if LegacyPlayerRecord.objects.filter(
        player_id__iexact=normalized_player_id
    ).exists():
        raise ValidationError(
            {"player_id": "这个玩家 ID 属于历史档案，不能作为新玩家 ID 使用。"}
        )
    if phone_conflicts.exists():
        raise ValidationError({"phone": "这个手机号已经绑定其他玩家。"})
    if LegacyPlayerRecord.objects.filter(phone=phone).exists():
        raise ValidationError(
            {"phone": "这个手机号存在历史档案，请使用“已有历史段位”入口。"}
        )
    return normalized_player_id


def _apply_legacy_statistics_baseline(*, record, statistics):
    statistics.historical_matches = record.historical_total_matches
    statistics.historical_first_count = record.historical_first_count
    statistics.historical_second_count = record.historical_second_count
    statistics.historical_third_count = record.historical_third_count
    statistics.historical_fourth_count = record.historical_fourth_count
    statistics.historical_highest_score = record.historical_highest_score
    statistics.historical_average_score = record.historical_average_score
    statistics.save(
        update_fields=(
            "historical_matches",
            "historical_first_count",
            "historical_second_count",
            "historical_third_count",
            "historical_fourth_count",
            "historical_highest_score",
            "historical_average_score",
            "updated_at",
        )
    )
    from matches.services import rebuild_player_statistics

    rebuild_player_statistics(statistics.player)


@transaction.atomic
def sync_claimed_legacy_player_statistics(*, legacy_record):
    record = (
        LegacyPlayerRecord.objects.select_for_update()
        .select_related("claimed_player")
        .get(pk=legacy_record.pk)
    )
    if (
        record.claim_status != LegacyPlayerRecord.ClaimStatus.CLAIMED
        or record.claimed_player_id is None
    ):
        raise ValidationError("只有已认领的历史档案可以同步统计数据。")
    if not record.has_complete_historical_statistics:
        raise ValidationError("请先完整填写历史总局数、名次次数和点数统计。")

    statistics = PlayerStatistics.objects.select_for_update().get(
        player=record.claimed_player
    )
    _apply_legacy_statistics_baseline(record=record, statistics=statistics)
    return statistics


@transaction.atomic
def complete_wechat_registration(
    *,
    registration_token,
    phone,
    venue,
    is_legacy_player,
    player_id="",
):
    token_hash = PlayerAccessToken.hash_token(registration_token)
    try:
        registration = WeChatRegistrationSession.objects.select_for_update().get(
            token_hash=token_hash
        )
    except WeChatRegistrationSession.DoesNotExist:
        _registration_error("注册凭证无效，请重新进行微信登录。")

    if not registration.is_active:
        _registration_error("注册凭证已过期或已使用，请重新进行微信登录。")

    identity_filter = Q(openid=registration.openid)
    if registration.unionid:
        identity_filter |= Q(unionid=registration.unionid)
    if WeChatIdentity.objects.filter(identity_filter).exists():
        _registration_error("该微信账号已经完成注册，请重新登录。")

    normalized_phone = phone.strip()
    legacy_record = None
    if is_legacy_player:
        legacy_record = (
            LegacyPlayerRecord.objects.select_for_update()
            .filter(phone=normalized_phone)
            .first()
        )
        if (
            legacy_record is None
            or legacy_record.claim_status != LegacyPlayerRecord.ClaimStatus.UNCLAIMED
        ):
            raise ValidationError(
                {"phone": "未找到可以认领的历史档案，请核对手机号或联系工作人员。"}
            )
        normalized_player_id = legacy_record.player_id
        if Player.objects.filter(player_id__iexact=normalized_player_id).exists():
            raise ValidationError(
                {"phone": "该历史档案暂时无法认领，请联系工作人员处理。"}
            )
    else:
        normalized_player_id = _validate_new_player_identity(
            player_id=player_id,
            phone=normalized_phone,
        )

    try:
        player = Player.objects.create(
            player_id=normalized_player_id,
            phone=None if is_legacy_player else normalized_phone,
            current_venue=venue,
            status=(
                Player.Status.PENDING_LEGACY_RATING
                if is_legacy_player
                else Player.Status.ACTIVE
            ),
            initialization_source=Player.InitializationSource.UNSET,
        )
        WeChatIdentity.objects.create(
            player=player,
            openid=registration.openid,
            unionid=registration.unionid,
        )
        if legacy_record is not None:
            legacy_record.claim_status = LegacyPlayerRecord.ClaimStatus.PENDING
            legacy_record.claimed_player = player
            legacy_record.save(
                update_fields=("claim_status", "claimed_player", "updated_at")
            )
    except IntegrityError as exc:
        raise ValidationError(
            "玩家 ID、手机号或微信身份已被使用，请重新登录后再试。"
        ) from exc

    if not is_legacy_player:
        player = initialize_player_with_defaults(player)

    registration.consumed_at = timezone.now()
    registration.save(update_fields=("consumed_at",))
    _, access_token = PlayerAccessToken.issue(player)
    return player, access_token


@transaction.atomic
def confirm_legacy_player_claim(*, legacy_record, confirmed_by):
    record = (
        LegacyPlayerRecord.objects.select_for_update()
        .select_related("claimed_player")
        .get(pk=legacy_record.pk)
    )
    if (
        record.claim_status != LegacyPlayerRecord.ClaimStatus.PENDING
        or record.claimed_player_id is None
    ):
        raise ValidationError("只有待确认的历史档案可以执行确认绑定。")
    if not record.has_complete_historical_statistics:
        raise ValidationError("请先完整填写历史总局数、名次次数和点数统计。")

    player = Player.objects.select_for_update().get(pk=record.claimed_player_id)
    if player.status != Player.Status.PENDING_LEGACY_RATING:
        raise ValidationError("申请认领的玩家已经不处于等待状态。")
    if Player.objects.exclude(pk=player.pk).filter(phone=record.phone).exists():
        raise ValidationError("该手机号已经绑定其他玩家，无法确认。")

    profile = RatingProfile.objects.select_for_update().get(player=player)
    if profile.is_initialized:
        raise ValidationError("该玩家的初始段位已经设置，无法重复确认。")

    confirmed_at = timezone.now()
    profile.initial_rank = record.current_rank
    profile.initial_pt = record.current_pt
    profile.initial_r = record.current_r
    profile.current_rank = record.current_rank
    profile.current_pt = record.current_pt
    profile.current_r = record.current_r
    profile.initialized_by = confirmed_by
    profile.initialized_at = confirmed_at
    profile.save(
        update_fields=(
            "initial_rank",
            "initial_pt",
            "initial_r",
            "current_rank",
            "current_pt",
            "current_r",
            "initialized_by",
            "initialized_at",
            "updated_at",
        )
    )

    statistics = PlayerStatistics.objects.select_for_update().get(player=player)
    _apply_legacy_statistics_baseline(record=record, statistics=statistics)

    player.phone = record.phone
    player.status = Player.Status.ACTIVE
    player.initialization_source = Player.InitializationSource.STAFF_LEGACY_ENTRY
    player.save(
        update_fields=(
            "phone",
            "status",
            "initialization_source",
            "updated_at",
        )
    )

    record.claim_status = LegacyPlayerRecord.ClaimStatus.CLAIMED
    record.confirmed_by = confirmed_by
    record.confirmed_at = confirmed_at
    record.save(
        update_fields=(
            "claim_status",
            "confirmed_by",
            "confirmed_at",
            "updated_at",
        )
    )

    RatingTransaction.objects.create(
        player=player,
        event_type=RatingTransaction.EventType.INITIAL_LEGACY,
        ruleset_version=RULESET_IDENTIFIER,
        rank_after=record.current_rank,
        pt_after=record.current_pt,
        r_after=record.current_r,
        note=f"由历史玩家档案 #{record.pk} 初始化",
        created_by=confirmed_by,
    )
    AuditLog.objects.create(
        actor=confirmed_by,
        venue=player.current_venue,
        player=player,
        action=AuditLog.Action.CONFIRM_LEGACY_CLAIM,
        object_type=record._meta.label,
        object_id=str(record.pk),
        changes={
            "claim_status": {
                "old": LegacyPlayerRecord.ClaimStatus.PENDING,
                "new": LegacyPlayerRecord.ClaimStatus.CLAIMED,
            }
        },
    )
    return player


@transaction.atomic
def abandon_legacy_claim_and_use_defaults(*, player, player_id, phone):
    locked_player = Player.objects.select_for_update().get(pk=player.pk)
    if locked_player.status != Player.Status.PENDING_LEGACY_RATING:
        raise ValidationError("只有等待确认的老玩家可以改按新玩家开始。")

    try:
        record = LegacyPlayerRecord.objects.select_for_update().get(
            claimed_player=locked_player,
            claim_status=LegacyPlayerRecord.ClaimStatus.PENDING,
        )
    except LegacyPlayerRecord.DoesNotExist as exc:
        raise ValidationError("没有找到待确认的历史档案，请联系工作人员。") from exc

    normalized_player_id = _validate_new_player_identity(
        player_id=player_id,
        phone=phone.strip(),
        current_player=locked_player,
    )

    record.claim_status = LegacyPlayerRecord.ClaimStatus.UNCLAIMED
    record.claimed_player = None
    record.save(update_fields=("claim_status", "claimed_player", "updated_at"))

    locked_player.player_id = normalized_player_id
    locked_player.phone = phone.strip()
    locked_player.save(update_fields=("player_id", "phone", "updated_at"))
    return initialize_player_with_defaults(locked_player)
