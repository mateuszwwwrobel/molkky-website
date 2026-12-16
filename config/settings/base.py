import os
from pathlib import Path

import dj_database_url
from django.utils.translation import gettext_lazy as _

BASE_DIR = Path(__file__).resolve().parent.parent.parent

INSTALLED_APPS = [
    # Project apps
    "apps.accounts",
    "apps.core",
    "apps.content",
    "apps.players",
    "apps.tournaments",
    "apps.rankings",
    # Wagtail
    "wagtail_localize",
    "wagtail_localize.locales",
    "wagtail.contrib.forms",
    "wagtail.contrib.redirects",
    "wagtail.contrib.settings",
    "wagtail.contrib.routable_page",
    "wagtail.embeds",
    "wagtail.sites",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail",
    "modelcluster",
    "taggit",
    # Frontend
    "django_htmx",
    "django_tailwind_cli",
    # Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.postgres",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.i18n",
                "wagtail.contrib.settings.context_processors.settings",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Databases – see apps/core/db.py.
# PostgreSQL: DATABASE_URL=postgres://user:pass@host:5432/molkky → schemas "cms" and "federation"
# (FEDERATION_DATABASE_URL may point the federation data to a different database).
# Without DATABASE_URL: two local SQLite files.
CMS_SCHEMA = os.environ.get("CMS_SCHEMA", "cms")
FEDERATION_SCHEMA = os.environ.get("FEDERATION_SCHEMA", "federation")


def _postgres(url, schema):
    config = dj_database_url.parse(url, conn_max_age=600)
    config["SCHEMA"] = schema
    config.setdefault("OPTIONS", {})["options"] = f"-c search_path={schema}"
    return config


if os.environ.get("DATABASE_URL"):
    DATABASES = {
        "default": _postgres(os.environ["DATABASE_URL"], CMS_SCHEMA),
        "federation": _postgres(
            os.environ.get("FEDERATION_DATABASE_URL", os.environ["DATABASE_URL"]), FEDERATION_SCHEMA
        ),
    }
    # Both aliases share one database; give tests separate databases, or Django would treat
    # them as one and migrate only the CMS side.
    DATABASES["federation"]["TEST"] = {"NAME": f"test_{DATABASES['federation']['NAME']}_federation"}
else:
    DATABASES = {
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db-cms.sqlite3"},
        "federation": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db-federation.sqlite3"},
    }
DATABASE_ROUTERS = ["apps.core.db.FederationRouter"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Internationalisation: Polish is the default (no URL prefix), English lives under /en/
LANGUAGE_CODE = "pl"
LANGUAGES = [
    ("pl", _("Polski")),
    ("en", _("English")),
]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Europe/Warsaw"
USE_I18N = True
USE_TZ = True

WAGTAIL_I18N_ENABLED = True
WAGTAIL_CONTENT_LANGUAGES = LANGUAGES

# Static and media files
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "assets"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Tailwind (standalone CLI, no Node.js needed)
TAILWIND_CLI_SRC_CSS = "frontend/tailwind.css"
TAILWIND_CLI_DIST_CSS = "css/tailwind.css"

# Wagtail
WAGTAIL_SITE_NAME = "Polska Federacja Mölkky"
WAGTAILADMIN_BASE_URL = "http://localhost:8000"
WAGTAILSEARCH_BACKENDS = {"default": {"BACKEND": "wagtail.search.backends.database"}}
WAGTAILDOCS_EXTENSIONS = ["csv", "docx", "key", "odt", "pdf", "pptx", "rtf", "txt", "xlsx", "zip"]

# Accounts: only federation board members have accounts; they log in to the CMS at /admin/.
LOGIN_URL = "wagtailadmin_login"

# Tournament registration e-mails: replies go to the organizers' mailbox; new registrations are
# announced to these addresses (comma-separated in the environment).
REGISTRATION_REPLY_TO = os.environ.get("REGISTRATION_REPLY_TO", "")
REGISTRATION_NOTIFY_EMAILS = [e.strip() for e in os.environ.get("REGISTRATION_NOTIFY_EMAILS", "").split(",") if e.strip()]
