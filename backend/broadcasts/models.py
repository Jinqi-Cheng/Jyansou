import uuid

from django.db import models
from django.utils import timezone


class BroadcastMessage(models.Model):
    class EventType(models.TextChoices):
        CHECK_IN = "CHECK_IN", "玩家入场"
        CHECK_OUT = "CHECK_OUT", "玩家出场"
        MATCH_STARTED = "MATCH_STARTED", "对局开始"
        MATCH_ENDED = "MATCH_ENDED", "对局结束"
        RANK_PROMOTION = "RANK_PROMOTION", "玩家升段"

    class Status(models.TextChoices):
        PENDING = "PENDING", "待发送"
        PROCESSING = "PROCESSING", "发送中"
        SENT = "SENT", "已发送"
        SKIPPED = "SKIPPED", "已跳过"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    venue = models.ForeignKey(
        "venues.Venue",
        verbose_name="所属雀庄",
        on_delete=models.PROTECT,
        related_name="broadcast_messages",
    )
    event_type = models.CharField(
        "事件类型",
        max_length=30,
        choices=EventType.choices,
    )
    deduplication_key = models.CharField(
        "幂等键",
        max_length=200,
        unique=True,
        editable=False,
    )
    target_group = models.CharField("目标微信群", max_length=100)
    content = models.TextField("消息内容")
    payload = models.JSONField("事件快照", default=dict, blank=True)
    status = models.CharField(
        "发送状态",
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    attempts = models.PositiveIntegerField("领取次数", default=0)
    available_at = models.DateTimeField("下次可领取时间", default=timezone.now)
    lease_token = models.UUIDField("租约令牌", null=True, blank=True, editable=False)
    leased_until = models.DateTimeField("租约到期时间", null=True, blank=True)
    last_error = models.TextField("最近错误", blank=True)
    sent_at = models.DateTimeField("发送时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "微信群播报消息"
        verbose_name_plural = "微信群播报消息"
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=("status", "available_at", "created_at")),
            models.Index(fields=("venue", "-created_at")),
        ]

    def __str__(self) -> str:
        return f"{self.get_event_type_display()} · {self.venue.name}"
