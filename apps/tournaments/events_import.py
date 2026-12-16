"""Upcoming tournaments from the event calendar of the old molkky.pl site (WP Event Manager)."""

import html
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from django.utils import timezone

from .history_import import CHAMPIONSHIPS, PODIUM_TITLES, fetch
from .models import Tournament

EVENTS_URL = "https://molkky.pl/wp-json/wp/v2/event_listing?per_page=100&_fields=link,title"
FORMATS = [("Debl", "doubles"), ("Trójk", "triples"), ("Czwórk", "teams"), ("Klubow", "teams"), ("Indywidual", "singles")]
_DATE = r"(\d{1,2})\.(\d{1,2})\.(\d{4})\s*godz\.\s*(\d{1,2}):(\d{2})"


@dataclass
class Event:
    title: str
    url: str
    text: str
    regulations: str = ""


def _lines(page):
    body = re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<head.*?</head>|<header.*?</header>|<footer.*?</footer>", "", page)
    return [line.strip() for line in html.unescape(re.sub(r"<[^>]+>", "\n", body)).splitlines() if line.strip()]


def fetch_events():
    events = []
    for item in json.loads(fetch(EVENTS_URL)):
        page = fetch(item["link"]).decode("utf-8")
        regulations = re.search(r'href="([^"]+)"[^>]*>\s*REGULAMIN', page)
        events.append(
            Event(
                html.unescape(item["title"]["rendered"]),
                item["link"],
                "\n".join(_lines(page)),
                html.unescape(regulations.group(1)) if regulations else "",
            )
        )
    return events


def _when(match, offset=0):
    day, month, year, hour, minute = (int(match.group(offset + i)) for i in range(1, 6))
    return timezone.make_aware(datetime(year, month, day, hour, minute))


def parse_event(event):
    """Tournament fields from an event page; raises ValueError when the page has no date."""
    text = event.text
    start = re.search(r"Date And Time\s+(\d{2})-(\d{2})-(\d{4})", text)
    if not start:
        raise ValueError(f"{event.title}: no date")
    start_date = date(int(start.group(3)), int(start.group(2)), int(start.group(1)))
    code = next((c for pattern, c in PODIUM_TITLES if re.search(pattern, event.title)), "")
    address = re.search(r"Lokalizacja\s+(.+)", text)
    address = address.group(1).strip() if address else ""
    city = re.search(r"\d{2}-\d{3}\s+(.+)$", address)
    limit = re.search(r"Maksymalna liczba \w+:\s*(\d+)", text)
    phases = [(_when(m), _when(m, 5)) for m in re.finditer(_DATE + r"\s*[–-]\s*" + _DATE, text)]

    intro = text.split("people viewed this event.", 1)[-1].split("Maksymalna liczba", 1)[0]
    intro = " ".join(intro.split())
    before_street = intro.split(" przy ul.", 1)[0] if " przy ul." in intro else ""
    venue = before_street.rsplit(" w ", 1)[-1].strip() if " w " in before_street else ""
    registration = text.split("Zapisy:", 1)[-1].split("Lista zapisanych", 1)[0]
    registration = [" ".join(line.split()) for line in re.split(r"\n(?=I+\s*\n?Faza|II Faza)", registration)]
    description = f"<p>{html.escape(intro)}</p>"
    if limit:
        description += f"<p>Maksymalna liczba zgłoszeń: {limit.group(1)}.</p>"
    if phases:
        description += "<p>Zapisy:</p><ul>" + "".join(
            f"<li>{html.escape(re.sub(r'^(I+) Faza( 1)?\s*', r'\1 faza: ', line))}</li>"
            for line in registration
            if re.search(_DATE, line)
        ) + "</ul>"
    description += f'<p>Zapisy prowadzone są na <a href="{html.escape(event.url)}">stronie turnieju na molkky.pl</a>.</p>'
    if event.regulations:
        description += f'<p><a href="{html.escape(event.regulations)}">Regulamin turnieju</a></p>'

    fields = {
        "name": event.title,
        "short_name": f"{code} {start_date.year}" if code else "",
        "series": code,
        "start_date": start_date,
        "city": city.group(1).strip() if city else address,
        "venue": venue,
        "address": address,
        "format": next((f for word, f in FORMATS if word in event.title), Tournament.Format.DOUBLES),
        "category": Tournament.Category.CHAMPIONSHIP if code in CHAMPIONSHIPS else Tournament.Category.RANKING,
        "ranking_multiplier": Decimal("1.50") if code in CHAMPIONSHIPS else Decimal("1.00"),
        "description": description,
        "max_teams": None,  # the limit is in the description: registration still runs on molkky.pl
        "registration_open": False,
    }
    if len(phases) >= 2:
        fields["members_registration_opens"] = phases[0][0]
        fields["registration_opens"] = phases[1][0]
        fields["registration_deadline"] = phases[1][1]
        members_rule = "100%" in text or "wyłącznie dla członków" in text
        fields["early_registration_rule"] = (
            Tournament.EarlyRule.ALL_MEMBERS if members_rule else Tournament.EarlyRule.ONE_MEMBER
        )
    elif phases:
        fields["registration_opens"], fields["registration_deadline"] = phases[0]
    return fields


def save_event(fields, rankings=()):
    """Create or update the tournament (matched by short name, else by name)."""
    lookup = {"short_name": fields["short_name"]} if fields["short_name"] else {"name": fields["name"]}
    tournament = Tournament.objects.filter(**lookup).first() or Tournament()
    for name, value in fields.items():
        setattr(tournament, name, value)
    tournament.is_published = True
    tournament.save()
    if rankings:
        tournament.rankings.add(*rankings)
        tournament.save()  # ParentalManyToManyField is written on save()
    return tournament
