"""Upcoming tournaments from the molkky.pl event calendar (see events_import.py)."""

from django.core.management.base import BaseCommand

from apps.rankings.models import Ranking
from apps.tournaments.events_import import fetch_events, parse_event, save_event


class Command(BaseCommand):
    help = "Create or update upcoming tournaments from the event calendar on molkky.pl."

    def handle(self, *args, **options):
        rolling = list(Ranking.objects.filter(is_rolling=True, mode=Ranking.Mode.AUTOMATIC))
        for event in fetch_events():
            try:
                fields = parse_event(event)
            except ValueError as exc:
                self.stdout.write(self.style.WARNING(str(exc)))
                continue
            # Championships and other ranked tournaments count towards the rolling ranking (PRM).
            tournament = save_event(fields, rolling)
            self.stdout.write(f"{tournament.start_date} {tournament.name} ({tournament.city})")
