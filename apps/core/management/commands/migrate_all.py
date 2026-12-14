from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.core.db import FEDERATION_DB


class Command(BaseCommand):
    help = "Migrate both databases (CMS and federation) and set up the board permission group."

    def handle(self, *args, **options):
        verbosity = options["verbosity"]
        self.stdout.write(self.style.MIGRATE_HEADING("CMS database (default):"))
        call_command("migrate", database="default", interactive=False, verbosity=verbosity)
        self.stdout.write(self.style.MIGRATE_HEADING("Federation database:"))
        call_command("migrate", database=FEDERATION_DB, interactive=False, verbosity=verbosity)
        call_command("setup_board_group", verbosity=verbosity)
