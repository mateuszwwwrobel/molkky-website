from django.test import TestCase
from wagtail.models import Locale, Page, Site

from apps.players.models import Player, PlayerStats

from .models import HomePage, MolkkotekaPage, NewsIndexPage, NewsPage
from .news_import import Converter, clean_url, import_news


class SiteTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        locale, _ = Locale.objects.get_or_create(language_code="pl")
        root = Page.get_first_root_node()
        self.home = root.add_child(instance=HomePage(title="Strona główna", slug="pl-home", locale=locale, hero_title="PFM"))
        Site.objects.update_or_create(is_default_site=True, defaults={"root_page": self.home, "hostname": "localhost"})
        self.news = self.home.add_child(instance=NewsIndexPage(title="Aktualności", slug="aktualnosci", locale=locale))


class FakeImage:
    def __init__(self, pk):
        self.pk = pk


class NewsImportTests(SiteTestCase):
    def test_clean_url(self):
        self.assertEqual(
            clean_url("https://l.facebook.com/l.php?u=https%3A%2F%2Fforms.gle%2Fabc%3Ffbclid%3Dx&amp;h=AT3"),
            "https://forms.gle/abc",
        )
        self.assertEqual(clean_url("https://molkky.pl/polski-ranking-molkky/"), "/rankingi/")
        self.assertEqual(clean_url("https://molkky.pl/aktualnosci/"), self.news.url)

    def test_converter(self):
        seen = []

        def image_for(url, alt=""):
            seen.append(url)
            return FakeImage(7)

        html = (
            '<div class="elementor"><div>Luźny tekst <b>pogrubiony</b></div></div>'
            "<h2>Zapisy</h2>"
            '<p style="color:red">Start <img class="emoji" src="https://static.xx.fbcdn.net/images/emoji.php/a.png" alt="✅"> '
            '<a href="https://forms.gle/x?fbclid=1">formularz</a><span>!</span></p>'
            '<p><img src="/wp-content/uploads/a-300x200.jpg" srcset="/wp-content/uploads/a-300x200.jpg 300w, '
            '/wp-content/uploads/a.jpg 1200w" alt="Plakat"></p>'
            '<ul><li>jeden</li><li><em>dwa</em></li></ul>'
        )
        blocks = Converter(image_for).convert(html)
        self.assertEqual([b["type"] for b in blocks], ["paragraph", "heading", "paragraph", "image", "paragraph"])
        self.assertEqual(blocks[0]["value"], "<p>Luźny tekst <b>pogrubiony</b></p>")
        self.assertEqual(blocks[1]["value"]["text"], "Zapisy")
        self.assertEqual(blocks[2]["value"], '<p>Start ✅ <a href="https://forms.gle/x">formularz</a>!</p>')
        self.assertEqual(seen, ["https://molkky.pl/wp-content/uploads/a.jpg"])  # the largest version
        self.assertEqual(blocks[3]["value"]["alt_text"], "Plakat")
        self.assertEqual(blocks[4]["value"], "<ul><li>jeden</li><li><i>dwa</i></li></ul>")

    def test_import_creates_and_updates(self):
        post = {
            "slug": "wiadomosc",
            "date": "2026-09-22T09:35:07",
            "date_gmt": "2026-09-22T07:35:07",
            "title": {"rendered": "HME 2027 &#8211; zapisy"},
            "excerpt": {"rendered": "<p>Krótko o zapisach [&hellip;]</p>"},
            "content": {"rendered": "<p>Treść</p>"},
            "featured_media": 0,
        }
        self.assertEqual(import_news([post], images=lambda url, alt="": None), (1, 0, 0))
        page = NewsPage.objects.get(slug="wiadomosc")
        self.assertEqual((page.title, str(page.date), page.intro), ("HME 2027 – zapisy", "2026-09-22", "Krótko o zapisach…"))
        self.assertEqual(self.client.get(page.url).status_code, 200)
        self.assertEqual(import_news([post], images=lambda url, alt="": None), (0, 1, 0))


class MolkkotekaTests(SiteTestCase):
    def test_app_and_profile_link(self):
        page = self.home.add_child(instance=MolkkotekaPage(title="Mölkkoteka", slug="molkkoteka", locale=self.home.locale))
        self.assertEqual(self.client.get(page.url).status_code, 200)
        app = self.client.get(page.url + "app/")
        self.assertEqual(app["X-Frame-Options"], "SAMEORIGIN")
        content = app.content.decode()
        self.assertNotIn("__SINGLES_URL__", content)
        self.assertNotIn("/wp-content/", content)

        player = Player.objects.create(first_name="Kamil", last_name="Sajkowski")
        PlayerStats.objects.create(player=player, singles_won=3, singles_lost=1, sets_won=6, sets_lost=3)
        response = self.client.get(player.get_absolute_url())
        self.assertContains(response, "75%")
        self.assertContains(response, "/molkkoteka/?tab=player&amp;zawodnik=Kamil+Sajkowski")
