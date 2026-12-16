"""Import tournaments, results and clubs from the old molkky.pl site (see history_import.py)."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.db import FEDERATION_DB
from apps.rankings.models import Ranking
from apps.rankings.services import recalculate_all
from apps.tournaments.history_import import SOURCES, fetch, link_ranking_columns, read_history, save_history

FILES = {"singles": "baza_singlowa.xlsx", "teams": "baza_druzynowa.xlsx", "ranking": "PRM.xlsx", "podiums": "wyniki.json"}


def ranking_state():
    return {
        ranking.name: sorted(ranking.entries.values_list("player__first_name", "player__last_name", "position", "points"))
        for ranking in Ranking.objects.filter(mode=Ranking.Mode.AUTOMATIC)
    }


class Command(BaseCommand):
    help = "Import tournament history, results and clubs from molkky.pl (Mölkkoteka, PRM, Wyniki page)."

    def add_arguments(self, parser):
        parser.add_argument("--dir", help="Read the files from this folder instead of downloading them.")
        parser.add_argument("--since", type=int, help="Only tournaments from this year on.")
        parser.add_argument("--dry-run", action="store_true", help="Show what would change, save nothing.")

    def handle(self, *args, dir=None, since=None, dry_run=False, **options):
        files = {}
        for key, name in FILES.items():
            if dir:
                files[key] = (Path(dir) / name).read_bytes()
            else:
                self.stdout.write(f"Downloading {SOURCES[key]}")
                files[key] = fetch(SOURCES[key])
        history = read_history(files)

        before = ranking_state()
        with transaction.atomic(using=FEDERATION_DB):
            summary, tournaments = save_history(history, since=since)
            summary["ranking_columns_linked"] = link_ranking_columns(tournaments)
            recalculate_all()
            after = ranking_state()
            for name in before:
                if before[name] != after.get(name):
                    changed = set(before[name]) ^ set(after.get(name, []))
                    self.stdout.write(self.style.WARNING(f"{name}: {len(changed)} rows differ, e.g. {sorted(changed)[:6]}"))
                else:
                    self.stdout.write(f"{name}: unchanged")
            if before != after and not dry_run:
                raise CommandError("The rankings would change – nothing saved. Check the differences above.")
            for warning in history.warnings:
                self.stdout.write(self.style.WARNING(warning))
            for key, value in summary.items():
                self.stdout.write(f"{key}: {value}")
            if dry_run:
                transaction.set_rollback(True, using=FEDERATION_DB)
                self.stdout.write("Dry run – nothing saved.")
