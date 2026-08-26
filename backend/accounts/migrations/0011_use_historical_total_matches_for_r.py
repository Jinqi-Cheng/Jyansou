from django.db import migrations, models


def fill_missing_historical_totals(apps, schema_editor):
    LegacyPlayerRecord = apps.get_model("accounts", "LegacyPlayerRecord")
    for record in LegacyPlayerRecord.objects.filter(
        historical_total_matches__isnull=True
    ).iterator():
        LegacyPlayerRecord.objects.filter(pk=record.pk).update(
            historical_total_matches=record.r_calculation_matches
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0010_legacyplayerrecord_historical_statistics"),
    ]

    operations = [
        migrations.RunPython(
            fill_missing_historical_totals,
            migrations.RunPython.noop,
        ),
        migrations.RemoveField(
            model_name="legacyplayerrecord",
            name="r_calculation_matches",
        ),
        migrations.AlterField(
            model_name="legacyplayerrecord",
            name="historical_total_matches",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="历史时期实际完成的总对局数；认领后同时作为 R 公式的初始对局数。",
                null=True,
                verbose_name="历史总对局数",
            ),
        ),
    ]
