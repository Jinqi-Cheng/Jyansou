import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q


class Venue(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "正常"
        INACTIVE = "INACTIVE", "停用"

    name = models.CharField("雀庄名称", max_length=100)
    code = models.SlugField(
        "系统编号",
        max_length=50,
        unique=True,
        editable=False,
    )
    status = models.CharField(
        "状态",
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    check_in_qr_version = models.PositiveIntegerField(
        "入场二维码版本",
        default=1,
        editable=False,
    )
    check_out_qr_version = models.PositiveIntegerField(
        "出场二维码版本",
        default=1,
        editable=False,
    )
    wechat_bot_enabled = models.BooleanField("启用微信群播报", default=False)
    wechat_group_name = models.CharField(
        "微信群名称",
        max_length=100,
        blank=True,
        help_text="必须与 Bot 微信中显示的群名称完全一致。",
    )
    wechat_group_id = models.CharField(
        "微信群内部 ID",
        max_length=100,
        blank=True,
        help_text="可选。解析成功后优先使用稳定的 chatroom ID。",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "雀庄"
        verbose_name_plural = "雀庄"
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = f"GM-V-{uuid.uuid4().hex.upper()}"
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if self.wechat_bot_enabled and not self.wechat_broadcast_target:
            raise ValidationError(
                {"wechat_group_name": "启用微信群播报前，请先填写微信群名称。"}
            )

    @property
    def wechat_broadcast_target(self) -> str:
        return self.wechat_group_id.strip() or self.wechat_group_name.strip()


class VenueVisit(models.Model):
    class CheckoutMethod(models.TextChoices):
        QR_CODE = "QR_CODE", "扫码出场"
        MANUAL_ADMIN = "MANUAL_ADMIN", "后台手动出场"

    venue = models.ForeignKey(
        Venue,
        verbose_name="所属雀庄",
        on_delete=models.PROTECT,
        related_name="visits",
    )
    player = models.ForeignKey(
        "accounts.Player",
        verbose_name="玩家",
        on_delete=models.PROTECT,
        related_name="venue_visits",
    )
    checked_in_at = models.DateTimeField("入场时间")
    checked_out_at = models.DateTimeField("出场时间", null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(
        "在场时长（分钟）",
        null=True,
        blank=True,
    )
    checkout_method = models.CharField(
        "出场方式",
        max_length=20,
        choices=CheckoutMethod.choices,
        blank=True,
        default="",
    )
    checked_out_by = models.ForeignKey(
        "accounts.User",
        verbose_name="出场操作人",
        on_delete=models.PROTECT,
        related_name="checked_out_venue_visits",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "玩家到店记录"
        verbose_name_plural = "玩家到店记录"
        ordering = ("-checked_in_at",)
        indexes = [
            models.Index(fields=("venue", "checked_out_at", "-checked_in_at")),
            models.Index(fields=("player", "-checked_in_at")),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("player",),
                condition=Q(checked_out_at__isnull=True),
                name="one_open_venue_visit_per_player",
            ),
            models.CheckConstraint(
                condition=(
                    Q(checked_out_at__isnull=True)
                    | Q(checked_out_at__gte=F("checked_in_at"))
                ),
                name="venue_visit_checkout_not_before_checkin",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.player.player_id} @ {self.venue.name}"

    @property
    def is_checked_in(self) -> bool:
        return self.checked_out_at is None
