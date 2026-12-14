from django.core.management import call_command
from django.test import TestCase


class SiteSmokeTests(TestCase):
    """Render every public section in both languages on the demo data."""

    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0, stdout=open("/dev/null", "w"))

    def test_pages_render(self):
        urls = [
            "/", "/aktualnosci/", "/zasady-gry/", "/kontakt/", "/turnieje/", "/turnieje/?when=past",
            "/rankingi/polski-ranking-molkky-2026/", "/zawodnicy/", "/kluby/", "/kluby/kolki-warszawa/",
            "/en/", "/en/news/", "/en/rules/", "/en/tournaments/", "/en/clubs/",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_language_switcher_links_to_translations(self):
        self.assertContains(self.client.get("/zasady-gry/"), 'href="/en/rules/"')
        self.assertContains(self.client.get("/en/tournaments/"), 'href="/turnieje/"')
        self.assertContains(self.client.get("/turnieje/"), "Kalendarz turniejów")
        self.assertContains(self.client.get("/en/tournaments/"), "Tournament calendar")

    def test_federation_data_is_in_its_own_database(self):
        from django.db import connections

        cms_tables = connections["default"].introspection.table_names()
        federation_tables = connections["federation"].introspection.table_names()
        self.assertIn("players_player", federation_tables)
        self.assertNotIn("players_player", cms_tables)
        self.assertIn("wagtailcore_page", cms_tables)
        self.assertNotIn("wagtailcore_page", federation_tables)

    def test_board_group_can_edit_federation_data(self):
        from django.contrib.auth import get_user_model

        member = get_user_model().objects.get(email="zarzad@example.com")
        self.assertTrue(member.has_perm("wagtailadmin.access_admin"))
        self.assertTrue(member.has_perm("tournaments.change_registration"))
        self.client.force_login(member)
        self.assertEqual(self.client.get("/admin/snippets/tournaments/registration/").status_code, 200)
        self.assertEqual(self.client.get("/admin/snippets/players/player/?q=nowak").status_code, 200)
