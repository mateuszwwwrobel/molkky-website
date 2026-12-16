"""Dates and cycles of the columns imported from molkky.pl (dates from the Mölkkoteka match data)."""

from datetime import date

from django.db import migrations

PLAYED_ON = {
    "DHMP 2026": "2026-02-07",
    "IHMP 2026": "2026-02-08",
    "GP1 2026": "2026-04-11",
    "GP2 2026": "2026-04-25",
    "TDT 2026": "2026-04-26",
    "KMP 2026": "2026-05-16",
    "TMP 2026": "2026-05-17",
    "FMC 2026": "2026-05-30",
    "M4U 2026": "2026-05-31",
    "IMP 2026": "2026-06-20",
    "DMP 2026": "2026-06-21",
    "LIGA 2026": "2026-06-28",  # no match data: the day the league was added to the PRM
    "GP3 2026": "2026-07-18",
    "MPJ 2026": "2026-07-19",
    "GP4 2026": "2026-08-01",
    "MIXT 2026": "2026-08-02",
    "GP5 2026": "2026-08-29",
    "CzMP 2026": "2026-08-30",
    "MM 2026": "2026-09-12",
}


def fill(apps, schema_editor):
    from apps.rankings.rolling import series_from_code

    RankingColumn = apps.get_model("rankings", "RankingColumn")
    for column in RankingColumn.objects.using(schema_editor.connection.alias).filter(tournament__isnull=True):
        code = " ".join(column.code.split())
        column.series = column.series or series_from_code(code)
        if column.played_on is None and code in PLAYED_ON:
            column.played_on = date.fromisoformat(PLAYED_ON[code])
        column.save(update_fields=["series", "played_on"])


class Migration(migrations.Migration):
    dependencies = [("rankings", "0008_remove_score_entry")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
