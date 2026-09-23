from django.db import models

from accounts.models import Player, User
from matches.models import Match
from venues.models import Venue


class AuditLog(models.Model):
    class Action(models.TextChoices):
        CREATE = "CREATE", "新增"
        UPDATE = "UPDATE", "修改"
        CANCEL_MATCH = "CANCEL_MATCH", "取消对局"
        COMPLETE_MATCH = "COMPLETE_MATCH", "完成对局"
        INVALIDATE_MATCH = "INVALIDATE_MATCH", "对局无效化"
        PHONE_REBIND = "PHONE_REBIND", "手机号换绑"
        INITIALIZE_RATING = "INITIALIZE_RATING", "录入初始段位"
        CONFIRM_LEGACY_CLAIM = "CONFIRM_LEGACY_CLAIM", "确认历史档案认领"
        MANUAL_CHECK_OUT = "MANUAL_CHECK_OUT", "后台手动出场"

    actor = models.ForeignKey(
        User,
        verbose_name="操作人",
        on_delete=models.PROTECT,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    venue = models.ForeignKey(
        Venue,
        verbose_name="关联雀庄",
        on_delete=models.PROTECT,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    player = models.ForeignKey(
        Player,
        verbose_name="关联玩家",
        on_delete=models.PROTECT,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    match = models.ForeignKey(
        Match,
        verbose_name="关联对局",
        on_delete=models.PROTECT,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    action = models.CharField("操作类型", max_length=30, choices=Action.choices)
    object_type = models.CharField("对象类型", max_length=100)
    object_id = models.CharField("对象 ID", max_length=100)
    changes = models.JSONField("变更内容", default=dict, blank=True)
    created_at = models.DateTimeField("操作时间", auto_now_add=True)

    class Meta:
        verbose_name = "审计日志"
        verbose_name_plural = "审计日志"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("object_type", "object_id")),
            models.Index(fields=("actor", "-created_at")),
        ]

    def __str__(self) -> str:
        return f"{self.get_action_display()} · {self.object_type} · {self.object_id}"
