from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("matches", "0004_match_validity"),
    ]

    operations = [
        migrations.RenameField(
            model_name="matchparticipant",
            old_name="r_calculation_matches_before",
            new_name="total_matches_before",
        ),
        migrations.RenameField(
            model_name="matchparticipant",
            old_name="r_calculation_matches_after",
            new_name="total_matches_after",
        ),
        migrations.AlterField(
            model_name="matchparticipant",
            name="total_matches_before",
            field=models.PositiveIntegerField(
                blank=True,
                null=True,
                verbose_name="赛前总对局数",
            ),
        ),
        migrations.AlterField(
            model_name="matchparticipant",
            name="total_matches_after",
            field=models.PositiveIntegerField(
                blank=True,
                null=True,
                verbose_name="赛后总对局数",
            ),
        ),
    ]
