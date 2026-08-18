import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from venues.models import Venue


player_id_validator = RegexValidator(
    regex=r"^[\w]{2,16}$",
    message="玩家 ID 只能包含中英文、数字和下划线，长度为 2～16 个字符。",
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
        max_length=20,
        unique=True,
        null=True,
        blank=True,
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
                and self.match_participations.filter(
                    match__status="IN_PROGRESS"
                ).exists()
            ):
                errors["current_venue"] = "存在进行中的对局时不能切换雀庄。"
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        previous_venue_id = None
        if self.pk:
            previous_venue_id = (
                type(self).objects.filter(pk=self.pk)
                .values_list("current_venue_id", flat=True)
                .first()
            )
        super().save(*args, **kwargs)
        if self.current_venue_id and self.current_venue_id != previous_venue_id:
            membership, _ = PlayerVenueMembership.objects.get_or_create(
                player=self,
                venue_id=self.current_venue_id,
            )
            if membership.pk:
                membership.save(update_fields=("last_selected_at",))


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
