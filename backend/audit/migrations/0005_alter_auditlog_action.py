from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("audit", "0004_alter_auditlog_action")]

    operations = [
        migrations.AlterField(
            model_name="auditlog",
            name="action",
            field=models.CharField(
                choices=[
                    ("CREATE", "新增"),
                    ("UPDATE", "修改"),
                    ("CANCEL_MATCH", "取消对局"),
                    ("COMPLETE_MATCH", "完成对局"),
                    ("INVALIDATE_MATCH", "对局无效化"),
                    ("PHONE_REBIND", "手机号换绑"),
                    ("INITIALIZE_RATING", "录入初始段位"),
                    ("CONFIRM_LEGACY_CLAIM", "确认历史档案认领"),
                    ("MANUAL_CHECK_OUT", "后台手动出场"),
                ],
                max_length=30,
                verbose_name="操作类型",
            ),
        )
    ]
