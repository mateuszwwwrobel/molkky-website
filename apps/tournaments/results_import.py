"""Import tournament results from an Excel file.

Expected sheet (first sheet, header row anywhere in the first 10 rows):

    Miejsce | Nazwa drużyny (optional) | Zawodnik 1 | Zawodnik 2 | …

A player cell holds "First Last"; several names in one cell may be separated by commas.
A place may be written as "5", "5." or "5-8" (a shared place, kept as a range; points for 5th). Players are matched with the
register by name; unknown names become new players.
"""

import difflib
import io
import re
from dataclasses import asdict, dataclass, field

from django.db import transaction
from django.utils.translation import gettext as _
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from apps.core.db import FEDERATION_DB
from apps.players.models import Player

from .models import Tournament, TournamentResult
from .services import PlayerEntry, players_by_name, team_size_limits

PLACE_HEADERS = ("miejsce", "place", "position", "poz")
TEAM_HEADERS = ("drużyn", "druzyn", "team", "nazwa")
PLAYER_HEADERS = ("zawodni", "gracz", "player", "imię", "imie", "osob")


class ResultsFileError(ValueError):
    pass


@dataclass
class ResultRow:
    place: int
    team_name: str = ""
    names: list = field(default_factory=list)
    place_to: int | None = None


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def _find_header(rows):
    for index, row in enumerate(rows[:10]):
        cells = [_text(c).casefold() for c in row]
        place = next((i for i, c in enumerate(cells) if c.startswith(PLACE_HEADERS) or c in ("m", "m.", "#")), None)
        if place is None:
            continue
        team = next((i for i, c in enumerate(cells) if i != place and any(h in c for h in TEAM_HEADERS)), None)
        players = [i for i, c in enumerate(cells) if i not in (place, team) and any(h in c for h in PLAYER_HEADERS)]
        if not players:  # no player headers: every other non-empty header is a player column
            players = [i for i, c in enumerate(cells) if i not in (place, team) and c]
        if players:
            return index, place, team, players
    raise ResultsFileError(
        _("Could not find the header row. The first row should contain: Place, Team name, Player 1, Player 2…")
    )


def _place(value, line):
    text = _text(value)
    match = re.match(r"^(\d+)\.?(?:\s*[-–]\s*(\d+))?", text)
    if not match:
        raise ResultsFileError(_("Row %(line)s: the place is not a number: “%(value)s”.") % {"line": line, "value": text})
    first = int(match.group(1))
    last = int(match.group(2)) if match.group(2) else None
    return first, (last if last and last > first else None)


def read_results(file):
    """Read an uploaded .xlsx file into a list of ResultRow."""
    try:
        workbook = load_workbook(file, read_only=True, data_only=True)
    except Exception as exc:
        raise ResultsFileError(_("This is not an Excel (.xlsx) file.")) from exc
    rows = [list(row) for row in workbook.worksheets[0].iter_rows(values_only=True)]
    header_index, place_col, team_col, player_cols = _find_header(rows)

    results = []
    for line, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        row = row + [None] * (max(player_cols + [place_col, team_col or 0]) + 1 - len(row))
        names = []
        for col in player_cols:
            names += [n.strip() for n in _text(row[col]).split(",") if n.strip()]
        team = _text(row[team_col]) if team_col is not None else ""
        if not names and not team and not _text(row[place_col]):
            continue  # empty line
        if not names:
            raise ResultsFileError(_("Row %(line)s: no players.") % {"line": line})
        place, place_to = _place(row[place_col], line)
        results.append(ResultRow(place, team, names, place_to))
    if not results:
        raise ResultsFileError(_("The file has no results."))
    return sorted(results, key=lambda r: r.place)


@dataclass
class PreviewPlayer:
    name: str
    player: Player | None
    status: str  # "found", "new", "ambiguous"
    suggestion: str = ""  # a similar name from the register, for new players


@dataclass
class PreviewRow:
    place: int
    team_name: str
    players: list
    points: object
    place_to: int | None = None


def preview(tournament, rows):
    """Match players and compute points. Returns (preview rows, warnings)."""
    from apps.rankings.services import tournament_points

    register = players_by_name()
    known_names = {" ".join(key): group[0].full_name for key, group in register.items()}
    minimum, maximum = team_size_limits(tournament)
    warnings, seen = [], {}
    preview_rows = []
    for row in rows:
        players = []
        for name in row.names:
            first, _sep, last = name.partition(" ")
            matches = register.get(PlayerEntry(first, last or first).key, []) if last else []
            status = "found" if len(matches) == 1 else ("ambiguous" if matches else "new")
            suggestion = ""
            if status == "new":
                close = difflib.get_close_matches(name.casefold(), known_names, n=1, cutoff=0.85)
                suggestion = known_names[close[0]] if close else ""
            players.append(PreviewPlayer(name, matches[0] if matches else None, status, suggestion))
            if not last:
                warnings.append(_("“%(name)s”: give the first and last name.") % {"name": name})
            if status == "ambiguous":
                warnings.append(
                    _("“%(name)s”: %(count)s players with this name in the register – the first one is used.")
                    % {"name": name, "count": len(matches)}
                )
            key = name.casefold()
            if key in seen:
                warnings.append(
                    _("“%(name)s” is listed twice (places %(a)s and %(b)s).") % {"name": name, "a": seen[key], "b": row.place}
                )
            seen[key] = row.place
        if not minimum <= len(players) <= maximum:
            warnings.append(
                _("Place %(place)s: %(count)s players – expected %(expected)s for this format.")
                % {
                    "place": row.place,
                    "count": len(players),
                    "expected": minimum if minimum == maximum else f"{minimum}–{maximum}",
                }
            )
        preview_rows.append(
            PreviewRow(row.place, row.team_name, players, tournament_points(tournament, row.place), row.place_to)
        )
    return preview_rows, warnings


def rows_to_session(rows):
    return [asdict(row) for row in rows]


def rows_from_session(data):
    return [ResultRow(**row) for row in data]


@transaction.atomic(using=FEDERATION_DB)
def save_results(tournament, rows):
    """Replace the tournament's results with the imported rows. Returns the number of new players."""
    tournament = Tournament.objects.select_for_update().get(pk=tournament.pk)
    tournament.results.all().delete()
    register = players_by_name()
    created = 0
    for row in rows:
        result = TournamentResult.objects.create(
            tournament=tournament, position=row.place, position_to=row.place_to, team_name=row.team_name
        )
        players = []
        for name in row.names:
            first, _sep, last = name.partition(" ")
            last = last or first
            matches = register.get(PlayerEntry(first, last).key)
            if not matches:
                matches = register[PlayerEntry(first, last).key] = [Player.objects.create(first_name=first, last_name=last)]
                created += 1
            players.append(matches[0])
        result.players.set(players)
        result.save()  # ParentalManyToManyField is written on save()
    return created


def template_workbook(tournament=None):
    """An .xlsx template with the expected columns (and as many player columns as the format needs)."""
    size = team_size_limits(tournament)[1] if tournament else 4
    wb = Workbook()
    ws = wb.active
    ws.title = _("Results")
    header = [_("Place"), _("Team name")] + [_("Player %(n)s") % {"n": i} for i in range(1, size + 1)]
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="D11515")
    examples = [["Jan Kowalski", "Anna Nowak", "Piotr Wiśniewski", "Ewa Zielińska", "Adam Mazur", "Ola Wójcik"],
                ["Kamil Lis", "Maria Dąbrowska", "Tomasz Krawczyk", "Zofia Kaczmarek", "Jakub Sowa", "Lena Kot"]]
    for place, names in enumerate(examples, start=1):
        ws.append([place, _("Example team") if size > 1 else ""] + names[:size])
    ws.column_dimensions["A"].width = 9
    for letter in "BCDEFGH":
        ws.column_dimensions[letter].width = 24
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
