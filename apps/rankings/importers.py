"""Import a ranking table (from the old molkky.pl site or a CSV file).

Expected layout, one row per player:

    position | first and last name | total | <tournament 1> | <tournament 2> | …

The header row holds the tournament short names (e.g. "GP1 2026"). Positions may repeat
(ex aequo). Players are matched with the register by name and created when missing.
"""

import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser

from django.db import transaction
from django.utils import timezone

from apps.core.db import FEDERATION_DB
from apps.players.models import Player
from apps.tournaments.services import PlayerEntry, players_by_name

from .models import Ranking, RankingColumn, RankingEntry, RankingScore
from .rolling import series_from_code
from .scoring import detect_rules


class RankingImportError(ValueError):
    pass


@dataclass
class ImportedRow:
    position: int
    name: str
    total: Decimal
    points: list = field(default_factory=list)


@dataclass
class ImportedTable:
    columns: list
    rows: list
    warnings: list = field(default_factory=list)


class _TableParser(HTMLParser):
    """Collects the cell texts of the first <table> in a page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self._row, self._cell, self._depth, self._done = [], None, None, 0, False

    def handle_starttag(self, tag, attrs):
        if self._done:
            return
        if tag == "table":
            self._depth += 1
        elif self._depth and tag == "tr":
            self._row = []
        elif self._depth and tag in ("td", "th"):
            self._cell = []

    def handle_endtag(self, tag):
        if self._done:
            return
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if any(self._row):
                self.rows.append(self._row)
            self._row = None
        elif tag == "table" and self._depth:
            self._depth -= 1
            self._done = self._depth == 0 and bool(self.rows)

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def read_html(text):
    parser = _TableParser()
    parser.feed(text)
    return parser.rows


def read_csv(text):
    dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t")
    return [row for row in csv.reader(io.StringIO(text), dialect) if any(cell.strip() for cell in row)]


def _number(value, what, line):
    value = (value or "0").strip().replace(",", ".").replace("\xa0", "") or "0"
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise RankingImportError(f"Row {line}: {what} is not a number: {value!r}") from exc


def parse_table(rows):
    """Turn raw rows (header first) into an ImportedTable, checking the totals."""
    if len(rows) < 2:
        raise RankingImportError("The table is empty.")
    header, body = rows[0], rows[1:]
    if len(header) < 3:
        raise RankingImportError("Expected columns: position, name, total, then one column per tournament.")
    columns = [code.strip() for code in header[3:]]
    table = ImportedTable(columns=columns, rows=[])
    for line, cells in enumerate(body, start=2):
        cells = cells + [""] * (len(header) - len(cells))
        try:
            position = int(cells[0].strip().rstrip("."))
        except ValueError as exc:
            raise RankingImportError(f"Row {line}: position is not a number: {cells[0]!r}") from exc
        name = " ".join(cells[1].split())
        if not name:
            raise RankingImportError(f"Row {line}: missing name.")
        points = [_number(cell, columns[i], line) for i, cell in enumerate(cells[3 : 3 + len(columns)])]
        total = _number(cells[2], "total", line)
        if columns and sum(points) != total:
            table.warnings.append(f"{name}: total {total} ≠ sum of tournaments {sum(points)}")
        table.rows.append(ImportedRow(position, name, total, points))
    return table


def split_name(full_name):
    """'Jan Kowalski' → ('Jan', 'Kowalski'); everything after the first word is the last name."""
    first, _, last = full_name.partition(" ")
    return first, last or first


@transaction.atomic(using=FEDERATION_DB)
def import_ranking(table, ranking, *, updated_at=None):
    """Replace the ranking's imported columns and entries with the table.

    Returns (players_created, warnings). Columns linked to tournaments are left alone; an
    automatic ranking is recalculated afterwards (PFM tie-break rules, tournament columns).
    """
    from .services import recalculate_ranking

    warnings = list(table.warnings)
    ranking.updated_at = updated_at or timezone.now()
    ranking.save()

    ranking.entries.all().delete()
    existing = {c.code: c for c in ranking.columns.filter(tournament__isnull=True)}
    RankingScore.objects.filter(column__in=existing.values()).delete()
    columns = []
    for index, code in enumerate(table.columns):
        column = existing.pop(code, None) or RankingColumn(ranking=ranking, code=code)
        column.sort_order = index - len(table.columns)  # before tournament columns
        column.series = column.series or series_from_code(code)
        rules = detect_rules(row.points[index] for row in table.rows)
        if rules:
            column.format, column.multiplier = rules
        else:
            warnings.append(f"{code}: could not tell the format and multiplier from the points")
        column.save()
        columns.append(column)
    for leftover in existing.values():
        leftover.delete()

    register = players_by_name()
    created = 0
    entries, scores = [], []
    for row in table.rows:
        first, last = split_name(row.name)
        matches = register.get(PlayerEntry(first, last).key, [])
        if len(matches) > 1:
            warnings.append(f"{row.name}: {len(matches)} players with this name, using the first one")
        if matches:
            player = matches[0]
        else:
            player = Player.objects.create(first_name=first, last_name=last)
            register[PlayerEntry(first, last).key] = [player]
            created += 1
        entry = RankingEntry(
            ranking=ranking,
            player=player,
            position=row.position,
            points=row.total,
            tournaments_played=sum(1 for p in row.points if p),
        )
        entries.append(entry)
        scores.append([(column, points) for column, points in zip(columns, row.points) if points])

    RankingEntry.objects.bulk_create(entries)
    RankingScore.objects.bulk_create(
        RankingScore(player=entry.player, column=column, points=points)
        for entry, entry_scores in zip(entries, scores)
        for column, points in entry_scores
    )
    if ranking.mode == Ranking.Mode.AUTOMATIC:
        recalculate_ranking(ranking)
        if updated_at:
            Ranking.objects.filter(pk=ranking.pk).update(updated_at=updated_at)
    return created, warnings
