import uuid

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("venues", "0006_venue_wechat_bot_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="BroadcastMessage",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "event_type",
                    models.CharField(
                        choices=[
                            ("CHECK_IN", "玩家入场"),
                            ("CHECK_OUT", "玩家出场"),
                            ("MATCH_STARTED", "对局开始"),
                            ("MATCH_ENDED", "对局结束"),
                            ("RANK_PROMOTION", "玩家升段"),
                        ],
                        max_length=30,
                        verbose_name="事件类型",
                    ),
                ),
                (
                    "deduplication_key",
                    models.CharField(
                        editable=False, max_length=200, unique=True, verbose_name="幂等键"
                    ),
                ),
                ("target_group", models.CharField(max_length=100, verbose_name="目标微信群")),
                ("content", models.TextField(verbose_name="消息内容")),
                ("payload", models.JSONField(blank=True, default=dict, verbose_name="事件快照")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("PENDING", "待发送"),
                            ("PROCESSING", "发送中"),
                            ("SENT", "已发送"),
                        ],
                        default="PENDING",
                        max_length=20,
                        verbose_name="发送状态",
                    ),
                ),
                ("attempts", models.PositiveIntegerField(default=0, verbose_name="领取次数")),
                (
                    "available_at",
                    models.DateTimeField(default=django.utils.timezone.now, verbose_name="下次可领取时间"),
                ),
                (
                    "lease_token",
                    models.UUIDField(blank=True, editable=False, null=True, verbose_name="租约令牌"),
                ),
                ("leased_until", models.DateTimeField(blank=True, null=True, verbose_name="租约到期时间")),
                ("last_error", models.TextField(blank=True, verbose_name="最近错误")),
                ("sent_at", models.DateTimeField(blank=True, null=True, verbose_name="发送时间")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="创建时间")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="更新时间")),
                (
                    "venue",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="broadcast_messages",
                        to="venues.venue",
                        verbose_name="所属雀庄",
                    ),
                ),
            ],
            options={
                "verbose_name": "微信群播报消息",
                "verbose_name_plural": "微信群播报消息",
                "ordering": ("created_at",),
            },
        ),
        migrations.AddIndex(
            model_name="broadcastmessage",
            index=models.Index(
                fields=["status", "available_at", "created_at"],
                name="broadcasts__status_802a65_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="broadcastmessage",
            index=models.Index(
                fields=["venue", "-created_at"],
                name="broadcasts__venue_i_637819_idx",
            ),
        ),
    ]
