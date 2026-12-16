"""Scores belong to players now (separate migration: data changes and ALTER TABLE apart)."""

from django.db import migrations


def scores_to_players(apps, schema_editor):
    RankingScore = apps.get_model("rankings", "RankingScore")
    db = schema_editor.connection.alias
    for score in RankingScore.objects.using(db).select_related("entry"):
        score.player_id = score.entry.player_id
        score.save(update_fields=["player"])


class Migration(migrations.Migration):
    dependencies = [("rankings", "0006_rolling_ranking")]

    operations = [migrations.RunPython(scores_to_players, migrations.RunPython.noop)]
