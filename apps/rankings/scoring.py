"""Ranking points from the PFM rules ("Podstawowa punktacja rankingowa", update of 22 January 2026).

Points for a place depend on the tournament format and are multiplied by the tournament's
rank multiplier (1.5 Polish Championships, 1.0 Grand Prix and Mölkky Masters, 0.5 other open
ranking tournaments, 0.25 restricted tournaments and local leagues). Fractions are rounded to
the nearest whole number, halves up (4.5 → 5).
"""

from decimal import ROUND_HALF_UP, Decimal

from django.utils.translation import gettext_lazy as _

SINGLES, DOUBLES, TRIPLES, TEAMS = "singles", "doubles", "triples", "teams"

# Places 1–26: one value per place, for (singles, doubles, triples, teams of four).
_PLACES = [
    (100, 85, 70, 65),
    (85, 65, 55, 45),
    (70, 55, 40, 36),
    (65, 45, 36, 28),
    (60, 40, 28, 24),
    (55, 36, 24, 21),
    (50, 32, 21, 18),
    (45, 28, 21, 15),
    (40, 24, 18, 12),
    (40, 24, 15, 12),
    (36, 21, 12, 10),
    (36, 21, 12, 10),
    (32, 18, 12, 8),
    (32, 18, 10, 8),
    (28, 15, 10, 6),
    (28, 15, 10, 6),
    (24, 12, 8, 6),
    (24, 12, 8, 4),
    (24, 12, 6, 4),
    (24, 12, 6, 4),
    (21, 10, 6, 4),
    (21, 10, 6, 3),
    (21, 10, 6, 3),
    (21, 10, 6, 3),
    (18, 8, 4, 3),
    (18, 8, 4, 2),
]

# Lower places come in ranges: (last place of the range, points…).
_RANGES = [
    (28, 18, 8, 3, 2),
    (30, 15, 6, 3, 2),
    (32, 15, 6, 3, 1),
    (37, 12, 4, 2, 1),
    (40, 12, 4, 1, 1),
    (48, 10, 3, 1, 1),
    (56, 8, 2, 1, 1),
    (64, 6, 1, 1, 1),
    (80, 4, 1, 1, 1),
    (96, 3, 1, 1, 1),
    (112, 2, 1, 1, 1),
]
_BELOW = (1, 1, 1, 1)  # 113th place and lower

_COLUMN = {SINGLES: 0, DOUBLES: 1, TRIPLES: 2, TEAMS: 3}

MULTIPLIERS = [
    (Decimal("1.50"), _("1.5 – open Polish Championships")),
    (Decimal("1.00"), _("1.0 – Grand Prix and Mölkky Masters")),
    (Decimal("0.50"), _("0.5 – other open ranking tournaments")),
    (Decimal("0.25"), _("0.25 – restricted tournaments (mixed, juniors) and local leagues")),
]


def base_points(tournament_format, place):
    """Points for a place before the multiplier."""
    if place < 1:
        raise ValueError("Place must be 1 or more.")
    column = _COLUMN[tournament_format]
    if place <= len(_PLACES):
        return _PLACES[place - 1][column]
    for last, *points in _RANGES:
        if place <= last:
            return points[column]
    return _BELOW[column]


def round_points(value):
    return Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def ranking_points(tournament_format, place, multiplier):
    return round_points(Decimal(base_points(tournament_format, place)) * Decimal(multiplier))


def tiebreak_key(total, scores):
    """Sort key: more points first, then the best single result, the second best, and so on."""
    return (-total, [-s for s in sorted(scores, reverse=True)])


FORMATS = [
    (SINGLES, _("Singles")),
    (DOUBLES, _("Doubles")),
    (TRIPLES, _("Triples")),
    (TEAMS, _("Teams (4+)")),
]
_LAST_LISTED_PLACE = 113  # every place from here on gets the same points


def places_for_points(tournament_format, multiplier, points):
    """Which places give these points: (first, last), last = None when open-ended.

    Returns None when no place gives exactly these points.
    """
    places = [p for p in range(1, _LAST_LISTED_PLACE + 1) if ranking_points(tournament_format, p, multiplier) == points]
    if not places:
        return None
    last = None if places[-1] == _LAST_LISTED_PLACE else places[-1]
    return places[0], last


def detect_rules(points):
    """Guess (format, multiplier) of a tournament from the points its players got.

    The best result is a win, and every value must be possible under the same rules.
    Returns None when nothing (or more than one combination) fits.
    """
    values = {Decimal(p) for p in points if p}
    if not values:
        return None
    best = max(values)
    fits = []
    for tournament_format, _label in FORMATS:
        for multiplier, _label in MULTIPLIERS:
            if ranking_points(tournament_format, 1, multiplier) != best:
                continue
            allowed = {ranking_points(tournament_format, p, multiplier) for p in range(1, _LAST_LISTED_PLACE + 1)}
            if values <= allowed:
                fits.append((tournament_format, multiplier))
    return fits[0] if len(fits) == 1 else None
