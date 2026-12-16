# molkky.pl – Polish Mölkky Federation website

Django 6 + Wagtail 8 (CMS) + HTMX + Tailwind CSS 4. Polish by default, English under `/en/`.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate_all      # both databases + the "Zarząd PFM" group
.venv/bin/python manage.py seed_demo        # fictional demo data (use --reset to regenerate)
.venv/bin/python manage.py tailwind runserver # Django + Tailwind watcher together
```

- Site: http://localhost:8000 – English: http://localhost:8000/en/
- CMS (board panel): http://localhost:8000/admin/ – `admin@example.com` / `admin` (superuser),
  `zarzad@example.com` / `zarzad2026` (board member)

Tailwind runs as a standalone binary (no Node.js). It is downloaded on first use to `.django_tailwind_cli/`.
`python manage.py tailwind build` builds the production CSS.

## Structure

| App | What it does |
|---|---|
| `apps/content` | Wagtail pages: home, news, standard pages (about, rules, national team…), contact form |
| `apps/tournaments` | Tournaments, results (entered inline in the CMS), public registration form |
| `apps/players` | Player register, clubs |
| `apps/rankings` | Rankings – automatic (calculated from results) or manual |
| `apps/accounts` | User model for board members (log in with e-mail) |
| `apps/core` | Database router, site settings, menu and language switcher, `migrate_all`, `seed_demo` |

## Accounts and registration

Editors manage everything in the Wagtail admin. **Pages** holds the content pages, and **Federation**
holds tournaments, registrations, players, clubs and rankings. Saving a tournament recalculates the automatic rankings.

Only federation board members have accounts. They log in to the CMS at `/admin/`.
New members are added in the CMS (Settings → Users) to the **Zarząd PFM** group, which grants
pages, media, site settings and all federation data. Run `python manage.py setup_board_group` to recreate the group.

Players do not have accounts. Teams register on the tournament page with a public form:
player names, contact e-mail and consent. Spam is blocked with a honeypot field and a minimum fill time.
The contact person gets a confirmation e-mail. Names that match exactly one player in the
register are linked to that player. The board confirms registrations under Federation → Registrations.

## Federation membership and early registration

Federation membership is paid per calendar year. The board records it on the player (CMS →
Federation → Players → "Federation membership"), or in the list under Federation → Memberships, which can be filtered by year and exported.

A tournament can open registration for members first:

- **registration for members opens** – start of the members-only window,
- **registration for everyone opens** – end of the window (required when the members' date is set),
- **early registration rule** – every player in the team must be a member, or at least one.

During the members-only window, a player counts as a member when a player in the register has
the same first and last name (case-insensitive) and a membership paid for the **year of the
tournament**. Players are trusted to enter their own names; the bot protection (honeypot,
minimum fill time, signed form token) stays on. Such registrations are marked as early
registrations (`is_early`).

## Databases

The site and the federation data are kept apart (`apps/core/db.py`):

| Alias | PostgreSQL schema | Contents |
|---|---|---|
| `default` | `cms` | Wagtail pages, images, documents, board accounts, sessions, settings |
| `federation` | `federation` | players, clubs, tournaments, results, registrations, rankings |

A database router sends the `players`, `tournaments` and `rankings` apps to `federation`. The
schemas are created automatically on connect. Without `DATABASE_URL` the two databases are local
SQLite files (`db-cms.sqlite3`, `db-federation.sqlite3`). Always migrate with `migrate_all`, or run
`migrate` and `migrate --database=federation`.

Federation records point to CMS images (club logo, player photo, tournament image) without a
database constraint, so never `select_related()` those fields. Wagtail admin search for federation
data uses ORM queries (`search_backend_name = None`), not the search index stored in the CMS.

## Rankings

Points follow the PFM rules ("Podstawowa punktacja rankingowa", update of 22 January 2026), in
`apps/rankings/scoring.py`:

- **Points for a place** depend on the tournament format (singles, doubles, triples, teams of four).
- **Multiplier:** each tournament has one (1.5 Polish Championships, 1.0 Grand Prix and Masters,
  0.5 other open tournaments, 0.25 restricted tournaments and local leagues). Halves round up.
- **Total:** a player's ranking score is the sum of all tournament columns. Of the local leagues,
  only the best one counts.
- **Ties:** equal totals are ordered by the best single result, then the second best, and so on.
  Players still equal share the place.

A ranking table has one column per tournament (`RankingColumn`):

- **Tournament columns** are linked to a tournament and calculated from its results. Every
  published tournament that counts towards the ranking gets one automatically, and deleting or
  unlinking the tournament removes it.
- **Imported columns** have no tournament and keep their points, e.g. history taken from the old site.

For the rolling Polish Ranking, delete the previous edition's column in the CMS when a new
edition is entered (Federation → Rankings → Tournament columns).

**Entering results:** CMS → Federation → Import results, or "Import results (Excel)" on a
tournament in the list. Upload an .xlsx file with `Place | Team name | Player 1 | Player 2 …`
(a template can be downloaded there). The preview shows the points and which players are new,
with suggestions for typos. Confirming replaces the tournament's results and recalculates the rankings.

### Importing a ranking

`import_ranking` reads a ranking table from a URL, an HTML file (first `<table>`) or a CSV file
with the columns: position, name, total, then one column per tournament (the header holds the
short tournament names, e.g. `GP1 2026`). Players are matched by name and created when missing.
The imported columns of an existing ranking with the same slug are replaced, and its tournament
columns stay.

```bash
python manage.py import_ranking https://molkky.pl/polski-ranking-molkky/ \
    --name "Polski Ranking Mölkky" --slug polski-ranking-molkky --season 2026 --as-of 2026-09-20
python manage.py import_ranking https://molkky.pl/ranking-road-to-masters-2026/ \
    --name "Road to Masters 2026" --slug road-to-masters-2026 --season 2026 --order 1
```

## Translations

UI strings are in English in the code. The Polish translation is in `locale/pl/LC_MESSAGES/django.po`
(URLs are translated too, e.g. `tournaments/` → `turnieje/`). After changing strings:

```bash
sudo apt install gettext   # once
python manage.py makemessages -l pl --ignore=.venv
# translate the new entries in django.po, then:
python manage.py compilemessages -l pl --ignore=.venv
```

Content pages are translated in the CMS: open a page and choose **Translate** (wagtail-localize).

## Tests

```bash
python manage.py test apps
```

## Deployment

See [DEPLOY.md](DEPLOY.md) (Linode, Nginx, Gunicorn, PostgreSQL, Let's Encrypt; in Polish).
On a public server, load demo data with `seed_demo --no-users`, so the demo accounts with
known passwords are not created.

## Configuration

`config/settings/dev.py` is the default (SQLite, DEBUG). Production uses `config.settings.production`. Variables can be put in a `.env` file in the project root (see `.env.example`); `manage.py` and the WSGI app load it:
`DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DATABASE_URL` (e.g. `postgres://user:pass@host:5432/molkky`),
optionally `FEDERATION_DATABASE_URL` (federation data in a different database), `CMS_SCHEMA` / `FEDERATION_SCHEMA`,
`WAGTAILADMIN_BASE_URL`, `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`.
