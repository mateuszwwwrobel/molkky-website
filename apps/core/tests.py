from django.core.management import call_command
from django.test import TestCase


class SiteSmokeTests(TestCase):
    """Render every public section in both languages on the demo data."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0, stdout=open("/dev/null", "w"))

    def test_pages_render(self):
        urls = [
            "/", "/aktualnosci/", "/zasady-gry/", "/kontakt/", "/turnieje/", "/turnieje/?when=past",
            "/rankingi/polski-ranking-molkky-2026/", "/zawodnicy/", "/kluby/", "/kluby/kolki-warszawa/",
            "/konto/login/", "/konto/signup/",
            "/en/", "/en/news/", "/en/rules/", "/en/tournaments/", "/en/clubs/", "/en/account/login/",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_language_switcher_links_to_translations(self):
        self.assertContains(self.client.get("/zasady-gry/"), 'href="/en/rules/"')
        self.assertContains(self.client.get("/en/tournaments/"), 'href="/turnieje/"')
        self.assertContains(self.client.get("/turnieje/"), "Kalendarz turniejów")
        self.assertContains(self.client.get("/en/tournaments/"), "Tournament calendar")
