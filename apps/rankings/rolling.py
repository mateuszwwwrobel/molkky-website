"""Which tournaments still count in a rolling ranking (PRM).

From the PFM ranking rules (22.01.2026):

* cyclic tournaments (Grand Prix rounds, Polish championships, Mölkky Masters, …) count until
  their next edition is played;
* when the next edition is not played, the last one stops counting one year after it was played.

In practice (checked against the PRM history 2023–2026) a cyclic tournament keeps counting past
the year when its next edition is already in the calendar, a little later than a year before.
Tournaments that are not part of a cycle count for one year.
"""

import re
from dataclasses import dataclass
from datetime import date

_CODE_YEAR = re.compile(r"^(.*?)[\s_-]*((?:19|20)\d\d)$")


def series_from_code(code):
    """"GP1 2026" → "GP1"; codes without a year give ""."""
    match = _CODE_YEAR.match(" ".join(code.split()))
    return match.group(1).strip() if match else ""


def one_year_after(day):
    try:
        return day.replace(year=day.year + 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year + 1, day=28)


@dataclass
class Edition:
    key: object
    series: str
    played_on: date | None
    has_points: bool = True


def counting(editions, today, scheduled=()):
    """Keys of the editions that count on `today`.

    `scheduled` holds (series, date) of tournaments in the calendar, e.g. next year's GP1.
    Editions without a date always count (nothing to go by).
    """
    counted = set()
    for edition in editions:
        if edition.played_on is None:
            counted.add(edition.key)
            continue
        if edition.played_on > today:
            continue
        if edition.series:
            replaced = any(
                other.series == edition.series
                and other.has_points
                and other.played_on is not None
                and edition.played_on < other.played_on <= today
                for other in editions
            )
            if replaced:
                continue
            next_planned = any(series == edition.series and day > edition.played_on for series, day in scheduled)
            if next_planned or today < one_year_after(edition.played_on):
                counted.add(edition.key)
        elif today < one_year_after(edition.played_on):
            counted.add(edition.key)
    return counted
