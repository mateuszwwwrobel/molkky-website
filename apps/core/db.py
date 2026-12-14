"""Database layout: the site (CMS) and the federation data live in separate databases/schemas.

- ``default``    – CMS: Wagtail pages, images, documents, board-member accounts, sessions, settings.
- ``federation`` – federation records: players, clubs, tournaments, registrations, results, rankings.

In PostgreSQL both aliases point to the same database, each with its own schema (``cms`` and
``federation``, set via ``search_path``). Locally, without PostgreSQL, they are two SQLite files.
Run migrations for both: ``python manage.py migrate_all``.
"""

FEDERATION_DB = "federation"
FEDERATION_APPS = {"players", "tournaments", "rankings"}


class FederationRouter:
    """Send the federation apps to the ``federation`` database, everything else to ``default``."""

    def db_for_read(self, model, **hints):
        if model._meta.app_label in FEDERATION_APPS:
            return FEDERATION_DB
        return None

    db_for_write = db_for_read

    def allow_relation(self, obj1, obj2, **hints):
        # Federation records may point to CMS images (club logo, player photo). Such foreign keys
        # are declared with db_constraint=False, so the relation exists only on the Django side.
        return True

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if app_label in FEDERATION_APPS:
            return db == FEDERATION_DB
        return db == "default"


def create_schema_on_connect(sender, connection, **kwargs):
    """Make sure the connection's PostgreSQL schema exists before Django uses it."""
    schema = connection.settings_dict.get("SCHEMA")
    if connection.vendor == "postgresql" and schema:
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
