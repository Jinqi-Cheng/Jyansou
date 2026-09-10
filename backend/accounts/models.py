import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from ratings.rules import RANK_CHOICES, rank_pt_validation_error
from venues.models import Venue


player_id_validator = RegexValidator(
    regex=r"^[\w]{2,16}$",
    message="玩家 ID 只能包含中英文、数字和下划线，长度为 2～16 个字符。",
)

phone_validator = RegexValidator(
    regex=r"^1[3-9]\d{9}$",
    message="请输入正确的 11 位中国大陆手机号。",
)

stored_phone_validator = RegexValidator(
    regex=r"^\d{11}$",
    message="手机号必须是 11 位数字。",
)


class User(AbstractUser):
    """Back-office user account.

    Player identities are modeled separately from staff accounts so WeChat
    authentication and Django Admin authentication remain independent.
    """

    venue = models.ForeignKey(
        Venue,
        verbose_name="所属雀庄",
        on_delete=models.PROTECT,
        related_name="staff_users",
        null=True,
        blank=True,
        help_text="平台管理员可以留空；普通工作人员应选择所属雀庄。",
    )

    class Meta:
        verbose_name = "工作人员账号"
        verbose_name_plural = "工作人员账号"


class Player(models.Model):
    MATCH_LOCKED_FIELDS = (
        "player_id",
        "phone",
        "current_venue_id",
        "status",
        "initialization_source",
    )
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "正常"
        PENDING_LEGACY_RATING = "PENDING_LEGACY_RATING", "历史段位待录入"
        DISABLED = "DISABLED", "停用"

    class InitializationSource(models.TextChoices):
        UNSET = "UNSET", "尚未选择"
        NEW_PLAYER_DEFAULT = "NEW_PLAYER_DEFAULT", "新玩家默认值"
        STAFF_LEGACY_ENTRY = "STAFF_LEGACY_ENTRY", "工作人员录入"

    player_id = models.CharField(
        "玩家 ID",
        max_length=16,
        unique=True,
        validators=(player_id_validator,),
    )
    phone = models.CharField(
        "绑定手机号",
        max_length=11,
        unique=True,
        null=True,
        blank=True,
        validators=(stored_phone_validator,),
        help_text="用于后台查找玩家和匹配历史档案，不用于短信验证或通知。",
    )
    current_venue = models.ForeignKey(
        Venue,
        verbose_name="当前雀庄",
        on_delete=models.PROTECT,
        related_name="current_players",
        null=True,
        blank=True,
    )
    status = models.CharField(
        "玩家状态",
        max_length=30,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    initialization_source = models.CharField(
        "初始段位来源",
        max_length=30,
        choices=InitializationSource.choices,
        default=InitializationSource.UNSET,
    )
    created_at = models.DateTimeField("注册时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "玩家"
        verbose_name_plural = "玩家"
        ordering = ("player_id",)
        indexes = [
            models.Index(fields=("status", "current_venue")),
        ]
        constraints = [
            models.UniqueConstraint(
                Lower("player_id"),
                name="unique_player_id_case_insensitive",
            ),
        ]

    def __str__(self) -> str:
        return self.player_id

    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def is_anonymous(self) -> bool:
        return False

    def clean(self) -> None:
        super().clean()
        errors = {}
        if self.current_venue_id and self.current_venue.status != Venue.Status.ACTIVE:
            errors["current_venue"] = "只能选择状态正常的雀庄。"
        if self.pk:
            previous_venue_id = (
                type(self).objects.filter(pk=self.pk)
                .values_list("current_venue_id", flat=True)
                .first()
            )
            if (
                previous_venue_id != self.current_venue_id
                and self.venue_visits.filter(
                    checked_out_at__isnull=True,
                ).exists()
            ):
                errors["current_venue"] = "已入场期间不能切换当前雀庄。"
            if (
                previous_venue_id != self.current_venue_id
                and self.match_participations.filter(
                    match__status="IN_PROGRESS"
                ).exists()
            ):
                errors["current_venue"] = "存在进行中的对局时不能切换雀庄。"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.phone:
            self.phone = self.phone.strip()
        previous_venue_id = None
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).values(
                *self.MATCH_LOCKED_FIELDS
            ).first()
            previous_venue_id = previous["current_venue_id"] if previous else None
            if previous:
                changed_fields = [
                    field
                    for field in self.MATCH_LOCKED_FIELDS
                    if previous[field] != getattr(self, field)
                ]
                if changed_fields and self.match_participations.filter(
                    is_active=True
                ).exists():
                    raise ValidationError(
                        "玩家在对局内，不能修改玩家 ID、手机号、所属雀庄或状态。"
                    )
        super().save(*args, **kwargs)
        if self.current_venue_id and self.current_venue_id != previous_venue_id:
            membership, _ = PlayerVenueMembership.objects.get_or_create(
                player=self,
                venue_id=self.current_venue_id,
            )
            if membership.pk:
                membership.save(update_fields=("last_selected_at",))


class LegacyPlayerRecord(models.Model):
    LOCKED_AFTER_CLAIM_FIELDS = (
        "player_id",
        "phone",
        "source_venue_id",
        "current_rank",
        "current_pt",
        "current_r",
        "historical_total_matches",
        "historical_first_count",
        "historical_second_count",
        "historical_third_count",
        "historical_fourth_count",
        "historical_highest_score",
        "historical_average_score",
    )

    class ClaimStatus(models.TextChoices):
        UNCLAIMED = "UNCLAIMED", "未认领"
        PENDING = "PENDING", "待工作人员确认"
        CLAIMED = "CLAIMED", "已认领"

    player_id = models.CharField(
        "历史玩家 ID",
        max_length=16,
        unique=True,
        validators=(player_id_validator,),
        help_text="老玩家原有的玩家 ID；认领成功后继续使用此 ID。",
    )
    phone = models.CharField(
        "历史登记手机号",
        max_length=11,
        unique=True,
        validators=(stored_phone_validator,),
    )
    source_venue = models.ForeignKey(
        Venue,
        verbose_name="档案来源雀庄",
        on_delete=models.PROTECT,
        related_name="legacy_player_records",
    )
    current_rank = models.CharField(
        "当前段位",
        max_length=50,
        choices=RANK_CHOICES,
        help_text="请从谷喵雀庄助手 v1.0 的固定段位中选择。",
    )
    current_pt = models.IntegerField(
        "当前 PT",
        null=True,
        blank=True,
        help_text="天凤位不再计算 PT，应留空。",
    )
    current_r = models.DecimalField("当前 R 值", max_digits=8, decimal_places=2)
    historical_total_matches = models.PositiveIntegerField(
        "历史总对局数",
        help_text="历史时期实际完成的总对局数；认领后同时作为 R 公式的初始对局数。",
    )
    historical_first_count = models.PositiveIntegerField(
        "历史一位次数"
    )
    historical_second_count = models.PositiveIntegerField(
        "历史二位次数"
    )
    historical_third_count = models.PositiveIntegerField(
        "历史三位次数"
    )
    historical_fourth_count = models.PositiveIntegerField(
        "历史四位次数"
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
    claim_status = models.CharField(
        "认领状态",
        max_length=20,
        choices=ClaimStatus.choices,
        default=ClaimStatus.UNCLAIMED,
        db_index=True,
    )
    claimed_player = models.OneToOneField(
        Player,
        verbose_name="申请认领的玩家",
        on_delete=models.PROTECT,
        related_name="legacy_record",
        null=True,
        blank=True,
    )
    confirmed_by = models.ForeignKey(
        User,
        verbose_name="确认人",
        on_delete=models.PROTECT,
        related_name="confirmed_legacy_player_records",
        null=True,
        blank=True,
    )
    confirmed_at = models.DateTimeField("确认时间", null=True, blank=True)
    created_at = models.DateTimeField("录入时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "历史玩家档案"
        verbose_name_plural = "历史玩家档案"
        ordering = ("player_id",)
        constraints = [
            models.UniqueConstraint(
                Lower("player_id"),
                name="unique_legacy_player_id_case_insensitive",
            ),
        ]
        indexes = [
            models.Index(fields=("source_venue", "claim_status")),
        ]

    def __str__(self) -> str:
        return f"{self.player_id} · {self.get_claim_status_display()}"

    @property
    def has_complete_historical_statistics(self) -> bool:
        count_values = (
            self.historical_total_matches,
            self.historical_first_count,
            self.historical_second_count,
            self.historical_third_count,
            self.historical_fourth_count,
        )
        if any(value is None for value in count_values):
            return False
        if self.historical_total_matches == 0:
            return (
                self.historical_highest_score is None
                and self.historical_average_score is None
            )
        return (
            self.historical_highest_score is not None
            and self.historical_average_score is not None
        )

    def clean(self) -> None:
        super().clean()
        errors = {}
        rank_pt_error = rank_pt_validation_error(self.current_rank, self.current_pt)
        if rank_pt_error:
            errors["current_pt"] = rank_pt_error
        if self.claim_status == self.ClaimStatus.UNCLAIMED and self.claimed_player_id:
            errors["claimed_player"] = "未认领档案不能关联玩家。"
        if self.claim_status != self.ClaimStatus.UNCLAIMED and not self.claimed_player_id:
            errors["claimed_player"] = "待确认或已认领档案必须关联玩家。"
        if self.claim_status == self.ClaimStatus.CLAIMED and not self.confirmed_by_id:
            errors["confirmed_by"] = "已认领档案必须记录确认人。"

        historical_fields = (
            "historical_total_matches",
            "historical_first_count",
            "historical_second_count",
            "historical_third_count",
            "historical_fourth_count",
            "historical_highest_score",
            "historical_average_score",
        )
        required_count_fields = historical_fields[:5]
        for field in required_count_fields:
            if getattr(self, field) is None:
                errors[field] = "历史迁移档案必须填写该统计字段。"

        count_values = [getattr(self, field) for field in required_count_fields]
        if all(value is not None for value in count_values):
            total_matches, *rank_counts = count_values
            if sum(rank_counts) != total_matches:
                errors["historical_total_matches"] = (
                    "历史一至四位次数之和必须等于历史总对局数。"
                )
            if total_matches == 0:
                if self.historical_highest_score is not None:
                    errors["historical_highest_score"] = (
                        "历史总对局数为 0 时，历史最高点数应留空。"
                    )
                if self.historical_average_score is not None:
                    errors["historical_average_score"] = (
                        "历史总对局数为 0 时，历史平均点数应留空。"
                    )
            else:
                if self.historical_highest_score is None:
                    errors["historical_highest_score"] = (
                        "有历史对局时必须填写历史最高点数。"
                    )
                if self.historical_average_score is None:
                    errors["historical_average_score"] = (
                        "有历史对局时必须填写历史平均点数。"
                    )
        if (
            self.historical_highest_score is not None
            and self.historical_average_score is not None
            and self.historical_highest_score < self.historical_average_score
        ):
            errors["historical_highest_score"] = (
                "历史最高点数不能低于历史平均点数。"
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.player_id = self.player_id.strip()
        self.phone = self.phone.strip()
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).values(
                "claim_status",
                *self.LOCKED_AFTER_CLAIM_FIELDS,
            ).first()
            if previous and previous["claim_status"] != self.ClaimStatus.UNCLAIMED:
                changed_fields = [
                    field
                    for field in self.LOCKED_AFTER_CLAIM_FIELDS
                    if previous[field] != getattr(self, field)
                ]
                if changed_fields:
                    raise ValidationError(
                        "历史档案进入认领流程后，初始评分和历史统计不得修改。"
                    )
        self.full_clean()
        super().save(*args, **kwargs)


class WeChatIdentity(models.Model):
    player = models.OneToOneField(
        Player,
        verbose_name="玩家",
        on_delete=models.CASCADE,
        related_name="wechat_identity",
    )
    openid = models.CharField("OpenID", max_length=128, unique=True)
    unionid = models.CharField(
        "UnionID",
        max_length=128,
        unique=True,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "微信身份"
        verbose_name_plural = "微信身份"

    def __str__(self) -> str:
        return f"{self.player.player_id} 的微信身份"


class WeChatRegistrationSession(models.Model):
    openid = models.CharField("OpenID", max_length=128, db_index=True)
    unionid = models.CharField(
        "UnionID",
        max_length=128,
        null=True,
        blank=True,
    )
    token_hash = models.CharField("注册票据摘要", max_length=64, unique=True)
    expires_at = models.DateTimeField("过期时间")
    consumed_at = models.DateTimeField("完成时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "微信注册会话"
        verbose_name_plural = "微信注册会话"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("openid", "expires_at")),
        ]

    def __str__(self) -> str:
        return f"微信注册会话 · {self.created_at:%Y-%m-%d %H:%M}"

    @classmethod
    def issue(cls, *, openid: str, unionid: str | None = None, lifetime_minutes=15):
        now = timezone.now()
        cls.objects.filter(openid=openid, consumed_at__isnull=True).update(
            consumed_at=now
        )
        raw_token = secrets.token_urlsafe(32)
        session = cls.objects.create(
            openid=openid,
            unionid=unionid or None,
            token_hash=PlayerAccessToken.hash_token(raw_token),
            expires_at=now + timedelta(minutes=lifetime_minutes),
        )
        return session, raw_token

    @property
    def is_active(self) -> bool:
        return self.consumed_at is None and self.expires_at > timezone.now()


class PlayerVenueMembership(models.Model):
    player = models.ForeignKey(
        Player,
        verbose_name="玩家",
        on_delete=models.CASCADE,
        related_name="venue_memberships",
    )
    venue = models.ForeignKey(
        Venue,
        verbose_name="雀庄",
        on_delete=models.PROTECT,
        related_name="player_memberships",
    )
    joined_at = models.DateTimeField("首次加入时间", auto_now_add=True)
    last_selected_at = models.DateTimeField("最近选择时间", auto_now=True)

    class Meta:
        verbose_name = "玩家雀庄关系"
        verbose_name_plural = "玩家雀庄关系"
        ordering = ("-last_selected_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("player", "venue"),
                name="unique_player_venue_membership",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.player.player_id} @ {self.venue.name}"


class PlayerAccessToken(models.Model):
    player = models.ForeignKey(
        Player,
        verbose_name="玩家",
        on_delete=models.CASCADE,
        related_name="access_tokens",
    )
    token_hash = models.CharField("令牌摘要", max_length=64, unique=True)
    expires_at = models.DateTimeField("过期时间")
    last_used_at = models.DateTimeField("最近使用时间", null=True, blank=True)
    revoked_at = models.DateTimeField("撤销时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "玩家登录令牌"
        verbose_name_plural = "玩家登录令牌"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("player", "expires_at")),
        ]

    def __str__(self) -> str:
        return f"{self.player.player_id} · {self.created_at:%Y-%m-%d %H:%M}"

    @staticmethod
    def hash_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @classmethod
    def issue(cls, player: Player, *, lifetime_days: int = 30):
        raw_token = secrets.token_urlsafe(32)
        token = cls.objects.create(
            player=player,
            token_hash=cls.hash_token(raw_token),
            expires_at=timezone.now() + timedelta(days=lifetime_days),
        )
        return token, raw_token

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and self.expires_at > timezone.now()
