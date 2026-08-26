from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ratings", "0006_ratingprofile_initial_r_calculation_matches"),
    ]

    operations = [
        migrations.AddField(
            model_name="playerstatistics",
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
            model_name="playerstatistics",
            name="historical_first_count",
            field=models.PositiveIntegerField(default=0, verbose_name="历史一位次数"),
        ),
        migrations.AddField(
            model_name="playerstatistics",
            name="historical_fourth_count",
            field=models.PositiveIntegerField(default=0, verbose_name="历史四位次数"),
        ),
        migrations.AddField(
            model_name="playerstatistics",
            name="historical_highest_score",
            field=models.IntegerField(
                blank=True, null=True, verbose_name="历史最高点数"
            ),
        ),
        migrations.AddField(
            model_name="playerstatistics",
            name="historical_second_count",
            field=models.PositiveIntegerField(default=0, verbose_name="历史二位次数"),
        ),
        migrations.AddField(
            model_name="playerstatistics",
            name="historical_third_count",
            field=models.PositiveIntegerField(default=0, verbose_name="历史三位次数"),
        ),
    ]
