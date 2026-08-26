from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0009_alter_legacyplayerrecord_current_pt_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="legacyplayerrecord",
            name="historical_average_score",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                max_digits=10,
                null=True,
                verbose_name="历史平均点数",
            ),
        ),
        migrations.AddField(
            model_name="legacyplayerrecord",
            name="historical_first_count",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="历史一位次数"
            ),
        ),
        migrations.AddField(
            model_name="legacyplayerrecord",
            name="historical_fourth_count",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="历史四位次数"
            ),
        ),
        migrations.AddField(
            model_name="legacyplayerrecord",
            name="historical_highest_score",
            field=models.IntegerField(
                blank=True, null=True, verbose_name="历史最高点数"
            ),
        ),
        migrations.AddField(
            model_name="legacyplayerrecord",
            name="historical_second_count",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="历史二位次数"
            ),
        ),
        migrations.AddField(
            model_name="legacyplayerrecord",
            name="historical_third_count",
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name="历史三位次数"
            ),
        ),
        migrations.AddField(
            model_name="legacyplayerrecord",
            name="historical_total_matches",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="历史时期实际完成的总对局数；与 R 计算对局数分开记录。",
                null=True,
                verbose_name="历史总对局数",
            ),
        ),
    ]
