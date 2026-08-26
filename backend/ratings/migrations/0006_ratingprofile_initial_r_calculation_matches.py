from django.db import migrations, models
from django.db.models import Count, F


def initialize_r_match_baselines(apps, schema_editor):
    RatingProfile = apps.get_model("ratings", "RatingProfile")
    LegacyPlayerRecord = apps.get_model("accounts", "LegacyPlayerRecord")

    legacy_counts = {
        record.claimed_player_id: record.r_calculation_matches
        for record in LegacyPlayerRecord.objects.filter(
            claim_status="CLAIMED",
            claimed_player__isnull=False,
        )
    }
    completed_counts = dict(
        RatingProfile.objects.values("player_id")
        .annotate(
            count=Count(
                "player__match_participations",
                filter=models.Q(
                    player__match_participations__match__status="COMPLETED",
                    player__match_participations__match__is_valid=True,
                ),
            )
        )
        .values_list("player_id", "count")
    )
    for profile in RatingProfile.objects.all().iterator():
        baseline = legacy_counts.get(
            profile.player_id,
            max(0, profile.r_calculation_matches - completed_counts.get(profile.player_id, 0)),
        )
        RatingProfile.objects.filter(pk=profile.pk).update(
            initial_r_calculation_matches=baseline
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0009_alter_legacyplayerrecord_current_pt_and_more"),
        ("matches", "0004_match_validity"),
        ("ratings", "0005_playerstatistics_historical_matches"),
    ]

    operations = [
        migrations.AddField(
            model_name="ratingprofile",
            name="initial_r_calculation_matches",
            field=models.PositiveIntegerField(
                default=0,
                editable=False,
                help_text="用于对局无效化后从初始状态重放结算。",
                verbose_name="初始 R 计算对局数",
            ),
        ),
        migrations.RunPython(initialize_r_match_baselines, migrations.RunPython.noop),
    ]
