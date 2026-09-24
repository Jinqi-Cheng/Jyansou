from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Player
from venues.models import Venue, VenueVisit
from venues.qr_codes import (
    CHECK_IN,
    CHECK_OUT,
    InvalidAttendanceQRCode,
    decode_attendance_qr_code,
)


INVALID_QR_MESSAGE = "二维码无效"


def _invalid_qr():
    raise ValidationError(INVALID_QR_MESSAGE, code="invalid_qr_code")


def _decode_and_get_venue(qr_code):
    try:
        payload = decode_attendance_qr_code(qr_code)
        venue = Venue.objects.get(pk=payload["venue_id"], status=Venue.Status.ACTIVE)
    except (InvalidAttendanceQRCode, Venue.DoesNotExist):
        _invalid_qr()
    expected_version = (
        venue.check_in_qr_version
        if payload["action"] == CHECK_IN
        else venue.check_out_qr_version
    )
    if payload["version"] != expected_version:
        _invalid_qr()
    return payload, venue


def _ensure_player_can_check_in(player):
    if player.status != Player.Status.ACTIVE:
        raise ValidationError("完成注册或历史数据迁移后才能入场。")
    if not player.current_venue_id:
        raise ValidationError("请先选择当前雀庄。")
    if player.current_venue.status != Venue.Status.ACTIVE:
        raise ValidationError("当前雀庄已停用，请联系雀庄工作人员。")


def get_current_visit(player):
    return (
        VenueVisit.objects.filter(player=player, checked_out_at__isnull=True)
        .select_related("venue", "player")
        .first()
    )


def get_latest_visit(player):
    return (
        VenueVisit.objects.filter(player=player)
        .select_related("venue", "player")
        .order_by("-checked_in_at")
        .first()
    )


def _ensure_player_can_check_out(player):
    from matches.models import MatchParticipant

    if MatchParticipant.objects.filter(
        player=player,
        is_active=True,
    ).exists():
        raise ValidationError("玩家在对局内无法出场，请先结束当前对局")


def _complete_check_out(*, visit, checkout_method, checked_out_by=None):
    checked_out_at = timezone.now()
    elapsed_seconds = max(
        0,
        int((checked_out_at - visit.checked_in_at).total_seconds()),
    )
    visit.checked_out_at = checked_out_at
    visit.duration_minutes = elapsed_seconds // 60
    visit.checkout_method = checkout_method
    visit.checked_out_by = checked_out_by
    visit.save(
        update_fields=(
            "checked_out_at",
            "duration_minutes",
            "checkout_method",
            "checked_out_by",
            "updated_at",
        )
    )
    from broadcasts.services import enqueue_check_out

    enqueue_check_out(visit)
    return visit


@transaction.atomic
def check_in_player(*, player, qr_code):
    # Lock only the player row. ``current_venue`` is nullable, so joining it in
    # this SELECT would produce a LEFT OUTER JOIN; PostgreSQL rejects FOR UPDATE
    # on the nullable side of that join. Accessing current_venue below performs
    # a separate query while the player row remains locked by this transaction.
    locked_player = Player.objects.select_for_update().get(pk=player.pk)
    _ensure_player_can_check_in(locked_player)
    payload, venue = _decode_and_get_venue(qr_code)
    if payload["action"] != CHECK_IN:
        raise ValidationError("请先入场")
    if venue.pk != locked_player.current_venue_id:
        raise ValidationError("你当前不属于这个雀庄，请先切换到该雀庄。")
    if get_current_visit(locked_player):
        raise ValidationError("玩家已经入场。")

    try:
        visit = VenueVisit.objects.create(
            venue=venue,
            player=locked_player,
            checked_in_at=timezone.now(),
        )
    except IntegrityError as exc:
        raise ValidationError("玩家已经入场。") from exc
    from broadcasts.services import enqueue_check_in

    enqueue_check_in(visit)
    return visit


@transaction.atomic
def check_out_player(*, player, qr_code):
    locked_player = Player.objects.select_for_update().get(pk=player.pk)
    payload, venue = _decode_and_get_venue(qr_code)
    if payload["action"] != CHECK_OUT:
        raise ValidationError("已经在场内")

    _ensure_player_can_check_out(locked_player)

    visit = (
        VenueVisit.objects.select_for_update()
        .select_related("venue", "player")
        .filter(player=locked_player, checked_out_at__isnull=True)
        .first()
    )
    if visit is None:
        raise ValidationError('玩家当前在场状态不是“已入场”。')
    if venue.pk != visit.venue_id:
        _invalid_qr()

    return _complete_check_out(
        visit=visit,
        checkout_method=VenueVisit.CheckoutMethod.QR_CODE,
    )


@transaction.atomic
def manual_check_out_visit(*, visit_id, actor):
    visit_player_id = (
        VenueVisit.objects.filter(pk=visit_id)
        .values_list("player_id", flat=True)
        .first()
    )
    if visit_player_id is None:
        raise ValidationError("到店记录不存在。")

    # Keep the lock order identical to QR checkout so the two checkout paths
    # cannot deadlock when they happen at nearly the same time.
    locked_player = Player.objects.select_for_update().get(pk=visit_player_id)
    _ensure_player_can_check_out(locked_player)
    visit = (
        VenueVisit.objects.select_for_update()
        .select_related("venue", "player")
        .filter(pk=visit_id, player=locked_player)
        .first()
    )
    if visit is None:
        raise ValidationError("到店记录不存在。")
    if not visit.is_checked_in:
        raise ValidationError("该玩家已经出场，无需重复操作。")

    visit = _complete_check_out(
        visit=visit,
        checkout_method=VenueVisit.CheckoutMethod.MANUAL_ADMIN,
        checked_out_by=actor,
    )

    from audit.models import AuditLog

    AuditLog.objects.create(
        actor=actor,
        venue=visit.venue,
        player=visit.player,
        action=AuditLog.Action.MANUAL_CHECK_OUT,
        object_type="VenueVisit",
        object_id=str(visit.pk),
        changes={
            "checkout_method": VenueVisit.CheckoutMethod.MANUAL_ADMIN,
            "checked_out_at": visit.checked_out_at.isoformat(),
            "duration_minutes": visit.duration_minutes,
        },
    )
    return visit
