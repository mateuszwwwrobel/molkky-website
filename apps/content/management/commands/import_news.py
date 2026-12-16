"""Import the news from the old WordPress site (molkky.pl) with their pictures."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.content.news_import import fetch_posts, import_news


class Command(BaseCommand):
    help = "Import news articles from molkky.pl (wp-json). Running it again updates them."

    def add_arguments(self, parser):
        parser.add_argument("--file", help="Read the posts from this JSON file instead of molkky.pl.")
        parser.add_argument("--remove-demo", action="store_true", help="Delete the placeholder articles.")

    def handle(self, *args, file=None, remove_demo=False, **options):
        posts = json.loads(Path(file).read_text()) if file else fetch_posts()
        created, updated, removed = import_news(posts, remove_demo=remove_demo)
        self.stdout.write(
            self.style.SUCCESS(f"News: {created} created, {updated} updated, {removed} placeholder articles removed.")
        )
