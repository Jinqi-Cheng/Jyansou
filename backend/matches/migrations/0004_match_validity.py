import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def initialize_completed_match_validity(apps, schema_editor):
    Match = apps.get_model("matches", "Match")
    Match.objects.filter(status="COMPLETED").update(is_valid=True)


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("matches", "0003_match_settlement_and_active_player_constraint"),
    ]

    operations = [
        migrations.AddField(
            model_name="match",
            name="invalid_reason",
            field=models.TextField(blank=True, verbose_name="无效原因"),
        ),
        migrations.AddField(
            model_name="match",
            name="invalidated_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="无效化时间"),
        ),
        migrations.AddField(
            model_name="match",
            name="invalidated_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="invalidated_matches",
                to=settings.AUTH_USER_MODEL,
                verbose_name="无效化操作人",
            ),
        ),
        migrations.AddField(
            model_name="match",
            name="is_valid",
            field=models.BooleanField(
                blank=True,
                default=None,
                help_text="进行中和已取消为空；正常已结束为是；无效化后的已结束对局为否。",
                null=True,
                verbose_name="对局是否有效",
            ),
        ),
        migrations.RunPython(
            initialize_completed_match_validity,
            migrations.RunPython.noop,
        ),
    ]
