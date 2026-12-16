import time
from datetime import timedelta

from django.core import mail, signing
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation

from apps.players.models import Player

from .forms import FORM_SALT
from .models import Registration, Tournament
from .services import PlayerEntry, register_team


def entries(*names):
    return [PlayerEntry(*name.split()) for name in names]


class RegistrationServiceTests(TestCase):
    databases = "__all__"

    def setUp(self):
        self.tournament = Tournament.objects.create(
            name="Puchar",
            city="Kraków",
            start_date=timezone.localdate() + timedelta(days=14),
            format=Tournament.Format.DOUBLES,
            registration_open=True,
            max_teams=1,
        )

    def register(self, *names, **kwargs):
        return register_team(
            tournament=self.tournament, players=entries(*names), contact_email="kapitan@example.com", **kwargs
        )

    def test_register_doubles_team(self):
        reg = self.register("Anna Nowak", "Piotr Król", team_name="Kołki")
        self.assertEqual(reg.status, Registration.Status.PENDING)
        self.assertEqual(reg.player_names, "Anna Nowak, Piotr Król")
        self.assertEqual(reg.display_name, "Kołki")

    def test_confirmation_email(self):
        self.register("Anna Nowak", "Piotr Król")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["kapitan@example.com"])
        self.assertIn("Anna Nowak", mail.outbox[0].body)

    def test_links_players_from_the_register(self):
        anna = Player.objects.create(first_name="Anna", last_name="Nowak")
        reg = self.register("anna NOWAK", "Piotr Król")
        linked = {p.full_name: p.player for p in reg.players.all()}
        self.assertEqual(linked["anna NOWAK"], anna)
        self.assertIsNone(linked["Piotr Król"])

    def test_wrong_team_size_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.register("Anna Nowak")

    def test_player_cannot_register_twice(self):
        self.tournament.max_teams = None
        self.tournament.save()
        self.register("Anna Nowak", "Łukasz Król")
        with self.assertRaisesMessage(ValidationError, "łukasz KRÓL"):
            self.register("Ewa Mazur", "łukasz KRÓL")

    def test_full_tournament_goes_to_waiting_list(self):
        self.register("Anna Nowak", "Piotr Król")
        reg = self.register("Ewa Mazur", "Jan Wróbel")
        self.assertEqual(reg.status, Registration.Status.WAITLIST)

    def test_cancelled_registration_frees_the_players(self):
        reg = self.register("Anna Nowak", "Piotr Król")
        reg.status = Registration.Status.CANCELLED
        reg.save()
        self.assertEqual(self.register("Anna Nowak", "Piotr Król").status, Registration.Status.PENDING)

    def test_closed_registration(self):
        self.tournament.registration_open = False
        self.tournament.save()
        with self.assertRaises(ValidationError):
            self.register("Anna Nowak", "Piotr Król")


class RegistrationFormViewTests(TestCase):
    databases = "__all__"

    def setUp(self):
        self.tournament = Tournament.objects.create(
            name="Puchar",
            city="Kraków",
            start_date=timezone.localdate() + timedelta(days=14),
            format=Tournament.Format.DOUBLES,
            registration_open=True,
        )
        self.url = reverse("tournaments:register", args=[self.tournament.slug])

    def form_data(self, started=None, **extra):
        data = {
            "team_name": "Kołki",
            "player_0_first_name": "Anna",
            "player_0_last_name": "Nowak",
            "player_1_first_name": "Piotr",
            "player_1_last_name": "Król",
            "contact_email": "kapitan@example.com",
            "consent": "on",
            "website": "",
            "started": signing.dumps(started or time.time() - 60, salt=FORM_SALT),
        }
        data.update(extra)
        return data

    def test_detail_page_shows_the_form_without_login(self):
        response = self.client.get(self.tournament.get_absolute_url())
        self.assertContains(response, 'name="player_1_last_name"')

    def test_register_without_account(self):
        response = self.client.post(self.url, self.form_data())
        self.assertRedirects(response, self.tournament.get_absolute_url())
        self.assertTrue(Registration.objects.filter(team_name="Kołki").exists())

    def test_htmx_returns_the_confirmation_fragment(self):
        response = self.client.post(self.url, self.form_data(), headers={"HX-Request": "true"})
        self.assertNotContains(response, "<html")
        self.assertContains(response, "kapitan@example.com")

    def test_consent_is_required(self):
        response = self.client.post(self.url, self.form_data(consent=""))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Registration.objects.exists())

    def test_honeypot_blocks_bots(self):
        self.client.post(self.url, self.form_data(website="http://spam.example"))
        self.assertFalse(Registration.objects.exists())

    def test_too_fast_submission_is_rejected(self):
        self.client.post(self.url, self.form_data(started=time.time()))
        self.assertFalse(Registration.objects.exists())

    def test_half_filled_player_row_is_an_error(self):
        data = self.form_data(player_1_last_name="")
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Registration.objects.exists())


class TournamentListTests(TestCase):
    databases = "__all__"

    def test_upcoming_and_archive(self):
        today = timezone.localdate()
        Tournament.objects.create(name="Przyszły", city="Gdańsk", start_date=today + timedelta(days=3))
        Tournament.objects.create(name="Miniony", city="Gdańsk", start_date=today - timedelta(days=3))
        url = reverse("tournaments:list")
        self.assertContains(self.client.get(url), "Przyszły")
        self.assertNotContains(self.client.get(url), "Miniony")
        self.assertContains(self.client.get(url, {"when": "past"}), "Miniony")
        partial = self.client.get(url, {"q": "gdańsk"}, headers={"HX-Request": "true"})
        self.assertNotContains(partial, "<html")


class MembersEarlyRegistrationTests(TestCase):
    databases = "__all__"

    def setUp(self):
        from apps.players.models import Membership

        now = timezone.now()
        self.tournament = Tournament.objects.create(
            name="Puchar Członków",
            city="Poznań",
            start_date=timezone.localdate() + timedelta(days=30),
            format=Tournament.Format.DOUBLES,
            registration_open=True,
            members_registration_opens=now - timedelta(days=1),
            registration_opens=now + timedelta(days=3),
        )
        year = self.tournament.membership_year
        self.anna = Player.objects.create(first_name="Anna", last_name="Nowak")
        self.lukasz = Player.objects.create(first_name="Łukasz", last_name="Król")
        self.ewa = Player.objects.create(first_name="Ewa", last_name="Mazur")
        Membership.objects.create(player=self.anna, year=year)
        Membership.objects.create(player=self.lukasz, year=year)
        Membership.objects.create(player=self.ewa, year=year - 1)  # only last year's fee

    def register(self, *names):
        return register_team(
            tournament=self.tournament, players=entries(*names), contact_email="kapitan@example.com"
        )

    def test_phases(self):
        now = timezone.now()
        t = self.tournament
        self.assertEqual(t.registration_phase(now - timedelta(days=2)), Tournament.Phase.NOT_YET)
        self.assertEqual(t.registration_phase(now), Tournament.Phase.MEMBERS)
        self.assertEqual(t.registration_phase(now + timedelta(days=4)), Tournament.Phase.OPEN)

    def test_members_can_register_early(self):
        reg = self.register("anna NOWAK", "ŁUKASZ król")  # case and Polish letters don't matter
        self.assertTrue(reg.is_early)
        self.assertEqual({p.player for p in reg.players.all()}, {self.anna, self.lukasz})

    def test_membership_must_be_for_the_tournament_year(self):
        with self.assertRaisesMessage(ValidationError, "Ewa Mazur"):
            self.register("Anna Nowak", "Ewa Mazur")

    def test_unknown_player_is_not_a_member(self):
        with self.assertRaisesMessage(ValidationError, "Jan Kowalski"):
            self.register("Anna Nowak", "Jan Kowalski")

    def test_namesake_with_membership_counts(self):
        from apps.players.models import Membership

        other_anna = Player.objects.create(first_name="Anna", last_name="Nowak", city="Gdańsk")
        Membership.objects.filter(player=self.anna).delete()
        Membership.objects.create(player=other_anna, year=self.tournament.membership_year)
        reg = self.register("Anna Nowak", "Łukasz Król")
        self.assertEqual(reg.players.get(first_name="Anna").player, other_anna)

    def test_one_member_rule(self):
        self.tournament.early_registration_rule = Tournament.EarlyRule.ONE_MEMBER
        self.tournament.save()
        reg = self.register("Anna Nowak", "Jan Kowalski")
        self.assertTrue(reg.is_early)
        with self.assertRaises(ValidationError):
            self.register("Ewa Mazur", "Jan Nowy")

    def test_everyone_can_register_after_the_members_window(self):
        self.tournament.registration_opens = timezone.now() - timedelta(minutes=1)
        self.tournament.save()
        reg = self.register("Jan Kowalski", "Ewa Mazur")
        self.assertFalse(reg.is_early)

    def test_closed_before_the_members_window(self):
        self.tournament.members_registration_opens = timezone.now() + timedelta(days=1)
        self.tournament.save()
        with self.assertRaises(ValidationError):
            self.register("Anna Nowak", "Łukasz Król")

    def test_window_dates_are_validated(self):
        self.tournament.registration_opens = None
        with self.assertRaises(ValidationError):
            self.tournament.full_clean()

    @translation.override("pl")  # earlier requests to /en/ leave English active in this thread
    def test_form_in_the_members_window(self):
        url = reverse("tournaments:register", args=[self.tournament.slug])
        page = self.client.get(self.tournament.get_absolute_url())
        self.assertContains(page, "Wcześniejsze zapisy dla członków PFM")
        data = {
            "player_0_first_name": "Anna",
            "player_0_last_name": "Nowak",
            "player_1_first_name": "Jan",
            "player_1_last_name": "Kowalski",
            "contact_email": "kapitan@example.com",
            "consent": "on",
            "started": signing.dumps(time.time() - 60, salt=FORM_SALT),
        }
        response = self.client.post(url, data)
        self.assertContains(response, "Jan Kowalski", status_code=400)
        data["player_1_first_name"], data["player_1_last_name"] = "Łukasz", "Król"
        self.assertRedirects(self.client.post(url, data), self.tournament.get_absolute_url())


def make_xlsx(rows):
    import io

    from openpyxl import Workbook

    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    buffer.name = "wyniki.xlsx"
    return buffer


class ResultsImportTests(TestCase):
    databases = "__all__"

    def setUp(self):
        from decimal import Decimal

        from apps.rankings.models import Ranking

        self.ranking = Ranking.objects.create(name="PRM", slug="prm")
        self.tournament = Tournament.objects.create(
            name="Deblowe Mistrzostwa Polski",
            short_name="DMP 2026",
            city="Żywiec",
            start_date=timezone.localdate() - timedelta(days=3),
            format=Tournament.Format.DOUBLES,
            ranking_multiplier=Decimal("1.5"),
        )
        self.tournament.rankings.add(self.ranking)
        self.tournament.save()
        self.kamil = Player.objects.create(first_name="Kamil", last_name="Sajkowski")
        self.rows = [
            ["Wyniki DMP 2026"],
            ["Miejsce", "Nazwa drużyny", "Zawodnik 1", "Zawodnik 2"],
            [1, "Zakręgleni", "kamil SAJKOWSKI", "Marcin Henkelman"],
            ["2.", "HuBa", "Hubert Pyzikiewicz", "Bartosz Michałowski"],
            ["3-4", "", "Łukasz Kmiecik, Mariusz Kordecki", None],
            [None, None, None, None],
        ]

    def test_read_and_preview(self):
        from .results_import import preview, read_results

        rows = read_results(make_xlsx(self.rows))
        self.assertEqual([(r.place, len(r.names)) for r in rows], [(1, 2), (2, 2), (3, 2)])
        preview_rows, warnings = preview(self.tournament, rows)
        self.assertEqual(warnings, [])
        self.assertEqual([p.status for p in preview_rows[0].players], ["found", "new"])
        self.assertEqual([r.points for r in preview_rows], [128, 98, 83])  # doubles ×1.5

        Player.objects.create(first_name="Marcin", last_name="Henkelman")
        typo = read_results(make_xlsx([["Miejsce", "Zawodnik"], [1, "Marcin Henkelmann"]]))
        player = preview(self.tournament, typo)[0][0].players[0]
        self.assertEqual((player.status, player.suggestion), ("new", "Marcin Henkelman"))

    def test_wrong_file_and_team_size_warning(self):
        from .results_import import ResultsFileError, preview, read_results

        with self.assertRaises(ResultsFileError):
            read_results(make_xlsx([["Imię", "Nazwisko"], ["Jan", "Kowalski"]]))
        _rows, warnings = preview(self.tournament, read_results(make_xlsx([["Miejsce", "Zawodnik"], [1, "Jan Kowalski"]])))
        self.assertEqual(len(warnings), 1)

    def test_admin_upload_preview_and_confirm(self):
        from django.contrib.auth.models import Group
        from django.core.management import call_command

        from apps.accounts.models import User

        call_command("setup_board_group", verbosity=0)
        user = User.objects.create_user(email="zarzad@example.com", password="x")
        user.groups.add(Group.objects.get(name="Zarząd PFM"))
        self.client.force_login(user)
        url = reverse("results_import:import")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(reverse("results_import:template") + f"?tournament={self.tournament.pk}").status_code, 200)

        response = self.client.post(url, {"step": "upload", "tournament": self.tournament.pk, "file": make_xlsx(self.rows)})
        self.assertContains(response, "Marcin Henkelman")
        self.assertFalse(self.tournament.results.exists())  # nothing saved before confirming

        response = self.client.post(url, {"step": "confirm"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.tournament.results.count(), 3)
        self.assertEqual(Player.objects.count(), 6)  # Kamil matched, 5 new
        entry = self.ranking.entries.get(player=self.kamil)
        self.assertEqual((entry.position, entry.points), (1, 128))
        self.assertEqual(self.ranking.columns.get().code, "DMP 2026")

    def test_import_requires_permission(self):
        from apps.accounts.models import User

        self.client.force_login(User.objects.create_user(email="nobody@example.com", password="x"))
        response = self.client.get(reverse("results_import:import"))
        self.assertNotEqual(response.status_code, 200)
