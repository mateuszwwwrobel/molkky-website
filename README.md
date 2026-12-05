# molkky.pl – Polish Mölkky Federation website

Django 6 + Wagtail 8 (CMS) + HTMX + Tailwind CSS 4. Polish by default, English under `/en/`.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo          # fictional demo data (use --reset to regenerate)
.venv/bin/python manage.py tailwind runserver # Django + Tailwind watcher together
```

- Site: http://localhost:8000 – English: http://localhost:8000/en/
- CMS: http://localhost:8000/admin/ – `admin@example.com` / `admin`
- Demo player account: `gracz@example.com` / `molkky2026`

Tailwind runs as a standalone binary (no Node.js). It is downloaded on first use to `.django_tailwind_cli/`.
`python manage.py tailwind build` builds the production CSS.

## Structure

| App | What it does |
|---|---|
| `apps/content` | Wagtail pages: home, news, standard pages (about, rules, national team…), contact form |
| `apps/tournaments` | Tournaments, results (entered inline in the CMS), online registration |
| `apps/players` | Players (profiles linked to user accounts), clubs |
| `apps/rankings` | Rankings – automatic (calculated from results) or manual |
| `apps/accounts` | User model (log in with e-mail) |
| `apps/core` | Site settings (contact, social links), menu and language switcher, `seed_demo` |

Editors manage everything in the Wagtail admin. **Pages** holds the content pages, and **Federation**
holds tournaments, registrations, players, clubs and rankings. Saving a tournament recalculates the automatic rankings.

### Rankings

The official rules are not defined yet. The provisional rule lives in `apps/rankings/services.py`:
the points table depends on the place, players below the table get participation points,
and an optional "best N results" limit applies. To change the rules, change `score_results()`. The tests are in `apps/rankings/tests.py`.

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

## Configuration

`config/settings/dev.py` is the default (SQLite, DEBUG). Production uses `config.settings.production`, with:
`DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DATABASE_URL` (e.g. `postgres://user:pass@host:5432/molkky`),
`WAGTAILADMIN_BASE_URL`, `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`.
