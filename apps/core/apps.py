from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"

    def ready(self):
        from django.db.backends.signals import connection_created

        from .db import create_schema_on_connect

        connection_created.connect(create_schema_on_connect, dispatch_uid="core.create_schema")
