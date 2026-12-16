"""Import a ranking table from a web page (first <table>) or a CSV file.

    python manage.py import_ranking https://molkky.pl/polski-ranking-molkky/ \\
        --name "Polski Ranking Mölkky" --as-of 2026-09-20
    python manage.py import_ranking ranking.csv --slug polski-ranking-molkky

Columns: position, name, total, then one column per tournament (header = short name).
An existing ranking with the same slug is replaced.
"""

import datetime
import urllib.request
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.players.models import polish_slugify
from apps.rankings.importers import RankingImportError, import_ranking, parse_table, read_csv, read_html
from apps.rankings.models import Ranking


class Command(BaseCommand):
    help = "Import a ranking (position, name, total, points per tournament) from a URL, an HTML or a CSV file."

    def add_arguments(self, parser):
        parser.add_argument("source", help="URL, .html or .csv file")
        parser.add_argument("--name", help="Ranking name (required for a new ranking).")
        parser.add_argument("--slug", help="Ranking slug (default: from the name).")
        parser.add_argument("--season", type=int)
        parser.add_argument("--description")
        parser.add_argument("--as-of", help="Date of the ranking, YYYY-MM-DD (default: now).")
        parser.add_argument("--order", type=int, help="Position among the rankings on the site.")

    def handle(self, *args, source, name, slug, season, description, as_of, order, **options):
        text, is_csv = self.read(source)
        try:
            table = parse_table(read_csv(text) if is_csv else read_html(text))
        except RankingImportError as exc:
            raise CommandError(str(exc)) from exc

        slug = slug or (polish_slugify(name) if name else None)
        if not slug:
            raise CommandError("Give --name or --slug.")
        ranking = Ranking.objects.filter(slug=slug).first()
        if ranking is None:
            if not name:
                raise CommandError(f"No ranking '{slug}' – give --name to create it.")
            ranking = Ranking(name=name, slug=slug)
        for field, value in (("name", name), ("season", season), ("description", description), ("sort_order", order)):
            if value is not None:
                setattr(ranking, field, value)

        updated_at = None
        if as_of:
            day = datetime.date.fromisoformat(as_of)
            updated_at = timezone.make_aware(datetime.datetime.combine(day, datetime.time(12)))

        created, warnings = import_ranking(table, ranking, updated_at=updated_at)
        for warning in warnings:
            self.stderr.write(self.style.WARNING(warning))
        self.stdout.write(
            self.style.SUCCESS(
                f"{ranking.name}: {len(table.rows)} entries, {len(table.columns)} tournaments, "
                f"{created} new players."
            )
        )

    def read(self, source):
        if source.startswith(("http://", "https://")):
            request = urllib.request.Request(source, headers={"User-Agent": "Mozilla/5.0 (ranking import)"})
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode("utf-8"), False
        path = Path(source)
        if not path.exists():
            raise CommandError(f"File not found: {source}")
        return path.read_text(encoding="utf-8-sig"), path.suffix.lower() in (".csv", ".txt")
