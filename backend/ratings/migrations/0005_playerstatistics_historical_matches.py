from django.db import migrations, models


def initialize_historical_matches(apps, schema_editor):
    LegacyPlayerRecord = apps.get_model("accounts", "LegacyPlayerRecord")
    PlayerStatistics = apps.get_model("ratings", "PlayerStatistics")
    for record in LegacyPlayerRecord.objects.filter(
        claim_status="CLAIMED",
        claimed_player__isnull=False,
    ).iterator():
        PlayerStatistics.objects.filter(player_id=record.claimed_player_id).update(
            historical_matches=record.r_calculation_matches,
            total_matches=record.r_calculation_matches,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0009_alter_legacyplayerrecord_current_pt_and_more"),
        ("ratings", "0004_alter_ratingprofile_current_rank_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="playerstatistics",
            name="historical_matches",
            field=models.PositiveIntegerField(
                default=0,
                help_text="历史玩家迁移时的对局数基线，不包含系统内新完成的对局。",
                verbose_name="历史迁移对局数",
            ),
        ),
        migrations.RunPython(initialize_historical_matches, migrations.RunPython.noop),
    ]
