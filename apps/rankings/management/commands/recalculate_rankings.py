"""Recalculate the automatic rankings – run daily (cron), so that old tournaments drop out of
rolling rankings on time even when no results are uploaded."""

from datetime import date

from django.core.management.base import BaseCommand

from apps.rankings.models import Ranking
from apps.rankings.services import recalculate_all


class Command(BaseCommand):
    help = "Recalculate automatic rankings (rolling rankings drop old tournaments)."

    def add_arguments(self, parser):
        parser.add_argument("--date", type=date.fromisoformat, help="Calculate as of this day (YYYY-MM-DD).")

    def handle(self, *args, date=None, **options):
        recalculate_all(today=date)
        for ranking in Ranking.objects.filter(mode=Ranking.Mode.AUTOMATIC):
            dropped = ranking.columns.filter(is_counted=False).count()
            self.stdout.write(f"{ranking.name}: {ranking.entries.count()} players, {dropped} columns not counted (dropped out or not played yet)")
