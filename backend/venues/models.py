import uuid

from django.db import models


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
