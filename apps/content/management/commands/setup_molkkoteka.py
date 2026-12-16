"""Put the Mölkkoteka on this site: upload its three Excel files to Documents and create the page.

Replaces a placeholder standard page with the slug "molkkoteka" (and its translation). Running it
again uploads the current files from molkky.pl (or --dir) as new documents for the page.
"""

from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from wagtail.documents import get_document_model
from wagtail.models import Locale

from apps.content.models import HomePage, MolkkotekaPage, StandardPage
from apps.tournaments.history_import import SOURCES, fetch

FILES = {
    "singles_data": ("singles", "baza_singlowa.xlsx", "Mölkkoteka – mecze singlowe"),
    "teams_data": ("teams", "baza_druzynowa.xlsx", "Mölkkoteka – mecze drużynowe"),
    "ranking_data": ("ranking", "PRM.xlsx", "Mölkkoteka – historia PRM"),
}
INTRO = {
    "pl": "Statystyki meczowe i rankingowe zawodników: bilans meczów, pojedynki, turnieje, historia rankingu.",
    "en": "Match and ranking statistics of the players: results, head-to-head, tournaments, ranking history.",
}


class Command(BaseCommand):
    help = "Create the Mölkkoteka page and upload its data files to Documents."

    def add_arguments(self, parser):
        parser.add_argument("--dir", help="Read the files from this folder instead of downloading them.")

    @transaction.atomic
    def handle(self, *args, dir=None, **options):
        Document = get_document_model()
        documents = {}
        for field, (source, filename, title) in FILES.items():
            data = (Path(dir) / filename).read_bytes() if dir else fetch(SOURCES[source])
            document = Document(title=title)
            document.file.save(filename, ContentFile(data), save=False)
            document.save()
            documents[field] = document
            self.stdout.write(f"Uploaded {filename} ({len(data) // 1024} kB)")

        pl, en = Locale.objects.get(language_code="pl"), Locale.objects.filter(language_code="en").first()
        page = self.page_for(pl, documents)
        if en and not MolkkotekaPage.objects.filter(locale=en).exists():
            anchor = self.remove_placeholder(en)
            copy = page.copy_for_translation(en, copy_parents=True).specific
            copy.intro = INTRO["en"]
            copy.save_revision().publish()
            if anchor:
                copy.move(anchor, pos="left")
        self.stdout.write(self.style.SUCCESS(f"Mölkkoteka: {page.url}"))

    @staticmethod
    def remove_placeholder(locale):
        """Delete the placeholder page; return the page that followed it (for the menu order)."""
        old = StandardPage.objects.filter(locale=locale, slug="molkkoteka").first()
        if old is None:
            return None
        anchor = old.get_next_sibling()
        old.delete()
        return anchor

    def page_for(self, locale, documents):
        page = MolkkotekaPage.objects.filter(locale=locale).first()
        if page is None:
            home = HomePage.objects.get(locale=locale)
            anchor = self.remove_placeholder(locale)
            page = home.add_child(
                instance=MolkkotekaPage(
                    title="Mölkkoteka", slug="molkkoteka", show_in_menus=True, locale=locale, intro=INTRO["pl"]
                )
            )
            if anchor:
                page.move(anchor, pos="left")  # keep its place in the menu
                page.refresh_from_db()
        for field, document in documents.items():
            setattr(page, field, document)
        page.save_revision().publish()
        # Other translations use the same files.
        for other in MolkkotekaPage.objects.exclude(pk=page.pk):
            for field, document in documents.items():
                setattr(other, field, document)
            other.save_revision().publish()
        return page
