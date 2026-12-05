from .base import *  # noqa: F403

DEBUG = True
SECRET_KEY = "django-insecure-dev-only-change-me"
ALLOWED_HOSTS = ["*"]

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}  # noqa: F405
