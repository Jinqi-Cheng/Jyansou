import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from accounts.models import Player, User
from ratings.rules import RULESET_CODE, RULESET_VERSION
from venues.models import Venue, VenueVisit


class Match(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = "IN_PROGRESS", "进行中"
        COMPLETED = "COMPLETED", "已结束"
        CANCELLED = "CANCELLED", "已取消"

    id = models.UUIDField("对局 ID", primary_key=True, default=uuid.uuid4, editable=False)
    venue = models.ForeignKey(
        Venue,
        verbose_name="所属雀庄",
        on_delete=models.PROTECT,
        related_name="matches",
    )
    status = models.CharField(
        "对局状态",
        max_length=20,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
    )
    created_by = models.ForeignKey(
        Player,
        verbose_name="开桌人",
        on_delete=models.PROTECT,
        related_name="created_matches",
    )
    automatic_seating = models.BooleanField("自动摸风", default=True)
    ruleset_code = models.CharField(
        "规则代码",
        max_length=50,
        default=RULESET_CODE,
    )
    ruleset_version = models.CharField(
        "规则版本",
        max_length=30,
        default=RULESET_VERSION,
        help_text="结算时必须永久保留该场对局所用的规则版本。",
    )
    started_at = models.DateTimeField("开始时间", default=timezone.now)
    completed_at = models.DateTimeField("结束时间", null=True, blank=True)
    is_valid = models.BooleanField(
        "对局是否有效",
        null=True,
        blank=True,
        default=None,
        help_text="进行中和已取消为空；正常已结束为是；无效化后的已结束对局为否。",
    )
    score_submitted_by = models.ForeignKey(
        Player,
        verbose_name="成绩提交人",
        on_delete=models.PROTECT,
        related_name="submitted_match_scores",
        null=True,
        blank=True,
    )
    score_submitted_at = models.DateTimeField("成绩提交时间", null=True, blank=True)
    invalidated_at = models.DateTimeField("无效化时间", null=True, blank=True)
    invalidated_by = models.ForeignKey(
        User,
        verbose_name="无效化操作人",
        on_delete=models.PROTECT,
        related_name="invalidated_matches",
        null=True,
        blank=True,
    )
    invalid_reason = models.TextField("无效原因", blank=True)
    cancelled_at = models.DateTimeField("取消时间", null=True, blank=True)
    cancelled_by = models.ForeignKey(
        User,
        verbose_name="取消操作人",
        on_delete=models.PROTECT,
        related_name="cancelled_matches",
        null=True,
        blank=True,
    )
    cancel_reason = models.TextField("取消原因", blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "对局"
        verbose_name_plural = "对局"
        ordering = ("-started_at",)
        indexes = [
            models.Index(fields=("venue", "status", "-started_at")),
            models.Index(fields=("created_by", "status")),
        ]

    def __str__(self) -> str:
        return f"{str(self.id)[:8]} · {self.venue.name}"

    def clean(self) -> None:
        super().clean()
        errors = {}
        previous = None
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).first()
        identity_changed = (
            self._state.adding
            or not previous
            or previous.venue_id != self.venue_id
            or previous.created_by_id != self.created_by_id
        )
        if identity_changed:
            if self.created_by.status != Player.Status.ACTIVE:
                errors["created_by"] = "只有状态正常的玩家可以创建对局。"
            elif self.created_by.current_venue_id != self.venue_id:
                errors["created_by"] = "开桌人的当前雀庄必须与对局所属雀庄一致。"
            elif not VenueVisit.objects.filter(
                player=self.created_by,
                venue=self.venue,
                checked_out_at__isnull=True,
            ).exists():
                errors["created_by"] = "开桌人尚未在当前雀庄入场。"
            if self.venue.status != Venue.Status.ACTIVE:
                errors["venue"] = "只能在状态正常的雀庄创建对局。"
        if previous:
            if (
                previous.status == self.Status.CANCELLED
                and self.status != self.Status.CANCELLED
            ):
                errors["status"] = "已取消的对局不能恢复。"
            if (
                previous.status == self.Status.COMPLETED
                and self.status != self.Status.COMPLETED
            ):
                errors["status"] = "已结束的对局不能更改状态。"
            if (
                self.status == self.Status.CANCELLED
                and previous.status != self.status
                and previous.status != self.Status.IN_PROGRESS
            ):
                errors["status"] = "只有进行中的对局可以取消。"
        if self.status == self.Status.CANCELLED and not self.cancel_reason.strip():
            errors["cancel_reason"] = "取消对局时必须填写取消原因。"
        if self.status != self.Status.COMPLETED and self.is_valid is not None:
            errors["is_valid"] = "进行中或已取消的对局不能设置有效性。"
        if self.is_valid is False:
            if not self.invalid_reason.strip():
                errors["invalid_reason"] = "将已结束对局设为无效时必须填写原因。"
            if not self.invalidated_by_id:
                errors["invalidated_by"] = "必须记录无效化操作人。"
            if not self.invalidated_at:
                errors["invalidated_at"] = "必须记录无效化时间。"
        if errors:
            raise ValidationError(errors)

    def validate_completion(self) -> None:
        participants = list(self.participants.all())
        if len(participants) != 4:
            raise ValidationError("完成对局前必须有且仅有四名玩家。")
        scores = [participant.final_score for participant in participants]
        if any(score is None for score in scores):
            raise ValidationError("完成对局前必须填写四名玩家的最终得分。")
        if sum(scores) != 100_000:
            raise ValidationError("四名玩家的最终得分之和必须等于 100000。")
        if any(score % 100 != 0 for score in scores):
            raise ValidationError("四名玩家的最终得分必须是 100 的整数倍。")

    def assign_ranks(self) -> None:
        self.validate_completion()
        seat_priority = {
            MatchParticipant.Seat.EAST: 0,
            MatchParticipant.Seat.SOUTH: 1,
            MatchParticipant.Seat.WEST: 2,
            MatchParticipant.Seat.NORTH: 3,
        }
        participants = sorted(
            self.participants.all(),
            key=lambda item: (-item.final_score, seat_priority[item.seat]),
        )
        for rank, participant in enumerate(
            participants,
            start=1,
        ):
            if participant.rank != rank:
                participant.rank = rank
                participant.save(update_fields=("rank", "updated_at"))


class MatchParticipant(models.Model):
    class Seat(models.TextChoices):
        EAST = "EAST", "东"
        SOUTH = "SOUTH", "南"
        WEST = "WEST", "西"
        NORTH = "NORTH", "北"

    match = models.ForeignKey(
        Match,
        verbose_name="对局",
        on_delete=models.CASCADE,
        related_name="participants",
    )
    player = models.ForeignKey(
        Player,
        verbose_name="玩家",
        on_delete=models.PROTECT,
        related_name="match_participations",
    )
    seat = models.CharField("座位", max_length=10, choices=Seat.choices)
    final_score = models.IntegerField("最终得分", null=True, blank=True)
    rank = models.PositiveSmallIntegerField("顺位", null=True, blank=True, editable=False)
    pt_delta = models.IntegerField("PT 变化", null=True, blank=True, editable=False)
    r_delta = models.DecimalField(
        "R 值变化",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        editable=False,
    )
    rank_before = models.CharField("赛前段位", max_length=50, blank=True)
    pt_before = models.IntegerField("赛前 PT", null=True, blank=True)
    r_before = models.DecimalField(
        "赛前 R 值", max_digits=8, decimal_places=2, null=True, blank=True
    )
    total_matches_before = models.PositiveIntegerField(
        "赛前总对局数", null=True, blank=True
    )
    rank_after = models.CharField("赛后段位", max_length=50, blank=True)
    pt_after = models.IntegerField("赛后 PT", null=True, blank=True)
    r_after = models.DecimalField(
        "赛后 R 值", max_digits=8, decimal_places=2, null=True, blank=True
    )
    total_matches_after = models.PositiveIntegerField(
        "赛后总对局数", null=True, blank=True
    )
    calculation_details = models.JSONField("结算明细", default=dict, blank=True)
    is_active = models.BooleanField("占用玩家", default=True, editable=False)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "对局成员"
        verbose_name_plural = "对局成员"
        ordering = ("match", "seat")
        constraints = [
            models.UniqueConstraint(
                fields=("match", "player"),
                name="unique_player_per_match",
            ),
            models.UniqueConstraint(
                fields=("match", "seat"),
                name="unique_seat_per_match",
            ),
            models.CheckConstraint(
                condition=models.Q(rank__isnull=True)
                | models.Q(rank__gte=1, rank__lte=4),
                name="valid_match_rank",
            ),
            models.UniqueConstraint(
                fields=("player",),
                condition=models.Q(is_active=True),
                name="unique_active_match_per_player",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.match} · {self.get_seat_display()} · {self.player.player_id}"

    def clean(self) -> None:
        super().clean()
        previous_player_id = None
        if self.pk:
            previous_player_id = (
                type(self).objects.filter(pk=self.pk)
                .values_list("player_id", flat=True)
                .first()
            )
        if not self._state.adding and previous_player_id == self.player_id:
            return
        errors = {}
        if self.player.status != Player.Status.ACTIVE:
            errors["player"] = "只有状态正常的玩家可以参加对局。"
        elif self.player.current_venue_id != self.match.venue_id:
            errors["player"] = "玩家的当前雀庄必须与对局所属雀庄一致。"
        elif not VenueVisit.objects.filter(
            player=self.player,
            venue=self.match.venue,
            checked_out_at__isnull=True,
        ).exists():
            errors["player"] = "玩家尚未在当前雀庄入场。"
        if errors:
            raise ValidationError(errors)
