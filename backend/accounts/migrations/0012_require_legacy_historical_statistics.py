from django.db import migrations, models


def initialize_missing_historical_counts(apps, schema_editor):
    LegacyPlayerRecord = apps.get_model("accounts", "LegacyPlayerRecord")
    count_fields = (
        "historical_total_matches",
        "historical_first_count",
        "historical_second_count",
        "historical_third_count",
        "historical_fourth_count",
    )
    for field in count_fields:
        LegacyPlayerRecord.objects.filter(**{f"{field}__isnull": True}).update(
            **{field: 0}
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0011_use_historical_total_matches_for_r"),
    ]

    operations = [
        migrations.RunPython(
            initialize_missing_historical_counts,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="legacyplayerrecord",
            name="historical_first_count",
            field=models.PositiveIntegerField(verbose_name="历史一位次数"),
        ),
        migrations.AlterField(
            model_name="legacyplayerrecord",
            name="historical_fourth_count",
            field=models.PositiveIntegerField(verbose_name="历史四位次数"),
        ),
        migrations.AlterField(
            model_name="legacyplayerrecord",
            name="historical_second_count",
            field=models.PositiveIntegerField(verbose_name="历史二位次数"),
        ),
        migrations.AlterField(
            model_name="legacyplayerrecord",
            name="historical_third_count",
            field=models.PositiveIntegerField(verbose_name="历史三位次数"),
        ),
        migrations.AlterField(
            model_name="legacyplayerrecord",
            name="historical_total_matches",
            field=models.PositiveIntegerField(
                help_text=(
                    "历史时期实际完成的总对局数；认领后同时作为 R "
                    "公式的初始对局数。"
                ),
                verbose_name="历史总对局数",
            ),
        ),
    ]
