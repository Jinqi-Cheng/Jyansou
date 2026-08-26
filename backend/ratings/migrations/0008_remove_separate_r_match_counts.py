from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("ratings", "0007_playerstatistics_historical_breakdown"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="ratingprofile",
            name="initial_r_calculation_matches",
        ),
        migrations.RemoveField(
            model_name="ratingprofile",
            name="r_calculation_matches",
        ),
    ]
