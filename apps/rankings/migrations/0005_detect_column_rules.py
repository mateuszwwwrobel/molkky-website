"""Fill in format and multiplier of the columns imported before they had these fields."""

from django.db import migrations


def detect(apps, schema_editor):
    from apps.rankings.scoring import detect_rules

    RankingColumn = apps.get_model("rankings", "RankingColumn")
    RankingScore = apps.get_model("rankings", "RankingScore")
    db = schema_editor.connection.alias
    for column in RankingColumn.objects.using(db).filter(tournament__isnull=True, format=""):
        points = RankingScore.objects.using(db).filter(column=column).values_list("points", flat=True)
        rules = detect_rules(points)
        if rules:
            column.format, column.multiplier = rules
            column.save(update_fields=["format", "multiplier"])


class Migration(migrations.Migration):
    dependencies = [("rankings", "0004_column_rules")]

    operations = [migrations.RunPython(detect, migrations.RunPython.noop)]
