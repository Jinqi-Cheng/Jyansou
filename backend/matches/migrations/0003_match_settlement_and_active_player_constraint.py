import django.db.models.deletion
from django.db import migrations, models


def mark_finished_participants_inactive(apps, schema_editor):
    MatchParticipant = apps.get_model("matches", "MatchParticipant")
    MatchParticipant.objects.exclude(match__status="IN_PROGRESS").update(
        is_active=False
    )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0009_alter_legacyplayerrecord_current_pt_and_more"),
        ("matches", "0002_alter_match_ruleset_code_alter_match_ruleset_version"),
    ]

    operations = [
        migrations.AddField(
            model_name="match",
            name="score_submitted_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="成绩提交时间"),
        ),
        migrations.AddField(
            model_name="match",
            name="score_submitted_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="submitted_match_scores",
                to="accounts.player",
                verbose_name="成绩提交人",
            ),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="calculation_details",
            field=models.JSONField(blank=True, default=dict, verbose_name="结算明细"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="is_active",
            field=models.BooleanField(default=True, editable=False, verbose_name="占用玩家"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="pt_after",
            field=models.IntegerField(blank=True, null=True, verbose_name="赛后 PT"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="pt_before",
            field=models.IntegerField(blank=True, null=True, verbose_name="赛前 PT"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="r_after",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="赛后 R 值"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="r_before",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="赛前 R 值"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="r_calculation_matches_after",
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name="赛后 R 计算对局数"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="r_calculation_matches_before",
            field=models.PositiveIntegerField(blank=True, null=True, verbose_name="赛前 R 计算对局数"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="rank_after",
            field=models.CharField(blank=True, max_length=50, verbose_name="赛后段位"),
        ),
        migrations.AddField(
            model_name="matchparticipant",
            name="rank_before",
            field=models.CharField(blank=True, max_length=50, verbose_name="赛前段位"),
        ),
        migrations.RunPython(
            mark_finished_participants_inactive,
            migrations.RunPython.noop,
        ),
        migrations.AddConstraint(
            model_name="matchparticipant",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_active", True)),
                fields=("player",),
                name="unique_active_match_per_player",
            ),
        ),
    ]
