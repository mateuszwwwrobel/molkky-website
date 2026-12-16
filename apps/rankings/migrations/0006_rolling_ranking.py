"""Rolling ranking (PRM): tournament dates and cycles on columns, scores kept per player."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("players", "0002_remove_license_number"),
        ("rankings", "0005_detect_column_rules"),
    ]

    operations = [
        migrations.AddField(
            model_name="ranking",
            name="is_rolling",
            field=models.BooleanField(
                default=False,
                help_text="Old tournaments drop out: a cyclic tournament when its next edition is played, others a year after they were played (like the PRM). Off = a season ranking, all columns count.",
                verbose_name="rolling ranking",
            ),
        ),
        migrations.AddField(
            model_name="rankingcolumn",
            name="played_on",
            field=models.DateField(blank=True, null=True, verbose_name="played on"),
        ),
        migrations.AddField(
            model_name="rankingcolumn",
            name="series",
            field=models.CharField(blank=True, help_text="E.g. GP1 – see the tournament form.", max_length=30, verbose_name="cycle"),
        ),
        migrations.AddField(
            model_name="rankingcolumn",
            name="is_counted",
            field=models.BooleanField(
                default=True, editable=False, help_text="False = dropped out of the rolling ranking.", verbose_name="counts"
            ),
        ),
        migrations.AddField(
            model_name="rankingscore",
            name="player",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="ranking_scores",
                to="players.player",
                verbose_name="player",
            ),
        ),
    ]
