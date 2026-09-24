from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("venues", "0005_venuevisit_checkout_metadata"),
    ]

    operations = [
        migrations.AddField(
            model_name="venue",
            name="wechat_bot_enabled",
            field=models.BooleanField(default=False, verbose_name="启用微信群播报"),
        ),
        migrations.AddField(
            model_name="venue",
            name="wechat_group_id",
            field=models.CharField(
                blank=True,
                help_text="可选。解析成功后优先使用稳定的 chatroom ID。",
                max_length=100,
                verbose_name="微信群内部 ID",
            ),
        ),
        migrations.AddField(
            model_name="venue",
            name="wechat_group_name",
            field=models.CharField(
                blank=True,
                help_text="必须与 Bot 微信中显示的群名称完全一致。",
                max_length=100,
                verbose_name="微信群名称",
            ),
        ),
    ]
