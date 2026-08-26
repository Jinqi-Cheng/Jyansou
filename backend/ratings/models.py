from django.core.exceptions import ValidationError
from django.db import models

from accounts.models import Player, User
from matches.models import Match
from ratings.rules import RANK_CHOICES, rank_pt_validation_error


class RatingProfile(models.Model):
    player = models.OneToOneField(
        Player,
        verbose_name="玩家",
        on_delete=models.CASCADE,
        related_name="rating_profile",
    )
    rating_system = models.CharField(
        "段位体系",
        max_length=50,
        default="GUMIAO_RIICHI",
    )
    initial_rank = models.CharField(
        "初始段位",
        max_length=50,
        choices=RANK_CHOICES,
        blank=True,
    )
    initial_pt = models.IntegerField("初始 PT", null=True, blank=True)
    initial_r = models.DecimalField(
        "初始 R 值",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
    )
    current_rank = models.CharField(
        "当前段位",
        max_length=50,
        choices=RANK_CHOICES,
        blank=True,
    )
    current_pt = models.IntegerField("当前 PT", null=True, blank=True)
    current_r = models.DecimalField(
        "当前 R 值",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
    )
    initialized_by = models.ForeignKey(
        User,
        verbose_name="初始值录入人",
        on_delete=models.PROTECT,
        related_name="initialized_rating_profiles",
        null=True,
        blank=True,
    )
    initialized_at = models.DateTimeField("初始值录入时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "玩家段位"
        verbose_name_plural = "玩家段位"

    def __str__(self) -> str:
        rank = self.current_rank or "未设置"
        return f"{self.player.player_id} · {rank}"

    def clean(self):
        super().clean()
        errors = {}
        initial_error = rank_pt_validation_error(
            self.initial_rank,
            self.initial_pt,
            allow_empty=True,
        )
        current_error = rank_pt_validation_error(
            self.current_rank,
            self.current_pt,
            allow_empty=True,
        )
        if initial_error:
            errors["initial_pt"] = initial_error
        if current_error:
            errors["current_pt"] = current_error
        if errors:
            raise ValidationError(errors)

    @property
    def is_initialized(self) -> bool:
        return bool(
            self.initial_rank
            and self.initial_r is not None
            and self.current_rank
            and self.current_r is not None
            and rank_pt_validation_error(self.initial_rank, self.initial_pt) is None
            and rank_pt_validation_error(self.current_rank, self.current_pt) is None
        )


class RatingTransaction(models.Model):
    class EventType(models.TextChoices):
        INITIAL_DEFAULT = "INITIAL_DEFAULT", "新玩家初始值"
        INITIAL_LEGACY = "INITIAL_LEGACY", "老玩家初始值"
        MATCH_SETTLEMENT = "MATCH_SETTLEMENT", "对局结算"
        MANUAL_CORRECTION = "MANUAL_CORRECTION", "后台修正"

    player = models.ForeignKey(
        Player,
        verbose_name="玩家",
        on_delete=models.PROTECT,
        related_name="rating_transactions",
    )
    match = models.ForeignKey(
        Match,
        verbose_name="关联对局",
        on_delete=models.PROTECT,
        related_name="rating_transactions",
        null=True,
        blank=True,
    )
    event_type = models.CharField("记录类型", max_length=30, choices=EventType.choices)
    ruleset_version = models.CharField("规则版本", max_length=30, blank=True)
    rank_before = models.CharField("变更前段位", max_length=50, blank=True)
    pt_before = models.IntegerField("变更前 PT", null=True, blank=True)
    r_before = models.DecimalField(
        "变更前 R 值",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
    )
    pt_delta = models.IntegerField("PT 变化", null=True, blank=True)
    r_delta = models.DecimalField(
        "R 值变化",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
    )
    rank_after = models.CharField("变更后段位", max_length=50, blank=True)
    pt_after = models.IntegerField("变更后 PT", null=True, blank=True)
    r_after = models.DecimalField(
        "变更后 R 值",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
    )
    note = models.TextField("备注", blank=True)
    created_by = models.ForeignKey(
        User,
        verbose_name="操作人",
        on_delete=models.PROTECT,
        related_name="created_rating_transactions",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField("记录时间", auto_now_add=True)

    class Meta:
        verbose_name = "段位变化记录"
        verbose_name_plural = "段位变化记录"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("player", "-created_at")),
            models.Index(fields=("match",)),
        ]

    def __str__(self) -> str:
        return f"{self.player.player_id} · {self.get_event_type_display()}"


class PlayerStatistics(models.Model):
    player = models.OneToOneField(
        Player,
        verbose_name="玩家",
        on_delete=models.CASCADE,
        related_name="statistics",
    )
    total_matches = models.PositiveIntegerField("总对局数", default=0)
    historical_matches = models.PositiveIntegerField(
        "历史迁移对局数",
        default=0,
        help_text="历史玩家迁移时的对局数基线，不包含系统内新完成的对局。",
    )
    historical_highest_score = models.IntegerField(
        "历史最高点数", null=True, blank=True
    )
    historical_average_score = models.DecimalField(
        "历史平均点数",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    historical_first_count = models.PositiveIntegerField(
        "历史一位次数", default=0
    )
    historical_second_count = models.PositiveIntegerField(
        "历史二位次数", default=0
    )
    historical_third_count = models.PositiveIntegerField(
        "历史三位次数", default=0
    )
    historical_fourth_count = models.PositiveIntegerField(
        "历史四位次数", default=0
    )
    highest_score = models.IntegerField("最高点数", null=True, blank=True)
    average_score = models.DecimalField(
        "平均点数",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    first_count = models.PositiveIntegerField("一位次数", default=0)
    second_count = models.PositiveIntegerField("二位次数", default=0)
    third_count = models.PositiveIntegerField("三位次数", default=0)
    fourth_count = models.PositiveIntegerField("四位次数", default=0)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "玩家统计"
        verbose_name_plural = "玩家统计"

    def __str__(self) -> str:
        return f"{self.player.player_id} · {self.total_matches} 局"
