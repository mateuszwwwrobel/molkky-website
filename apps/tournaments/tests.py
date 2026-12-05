from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.players.models import Player

from .models import Registration, Tournament
from .services import cancel_registration, register_team


class RegistrationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("gracz@example.com", "haslo-12345")
        self.captain = Player.objects.create(first_name="Anna", last_name="Nowak", user=self.user)
        self.partner = Player.objects.create(first_name="Piotr", last_name="Król")
        self.other = Player.objects.create(first_name="Ewa", last_name="Mazur")
        self.tournament = Tournament.objects.create(
            name="Puchar",
            city="Kraków",
            start_date=timezone.localdate() + timedelta(days=14),
            format=Tournament.Format.DOUBLES,
            registration_open=True,
            max_teams=1,
        )

    def test_register_doubles_team(self):
        reg = register_team(tournament=self.tournament, user=self.user, captain=self.captain, partners=[self.partner])
        self.assertEqual(reg.status, Registration.Status.PENDING)
        self.assertEqual(set(reg.players.all()), {self.captain, self.partner})

    def test_wrong_team_size_is_rejected(self):
        with self.assertRaises(ValidationError):
            register_team(tournament=self.tournament, user=self.user, captain=self.captain, partners=[])

    def test_player_cannot_register_twice(self):
        register_team(tournament=self.tournament, user=self.user, captain=self.captain, partners=[self.partner])
        with self.assertRaisesMessage(ValidationError, "Piotr Król"):
            register_team(tournament=self.tournament, user=self.user, captain=self.other, partners=[self.partner])

    def test_full_tournament_goes_to_waiting_list(self):
        register_team(tournament=self.tournament, user=self.user, captain=self.captain, partners=[self.partner])
        third = Player.objects.create(first_name="Jan", last_name="Wróbel")
        reg = register_team(tournament=self.tournament, user=None, captain=self.other, partners=[third])
        self.assertEqual(reg.status, Registration.Status.WAITLIST)

    def test_closed_registration(self):
        self.tournament.registration_open = False
        self.tournament.save()
        with self.assertRaises(ValidationError):
            register_team(tournament=self.tournament, user=self.user, captain=self.captain, partners=[self.partner])

    def test_cancel_frees_the_players(self):
        reg = register_team(tournament=self.tournament, user=self.user, captain=self.captain, partners=[self.partner])
        cancel_registration(reg, self.user)
        reg = register_team(tournament=self.tournament, user=self.user, captain=self.captain, partners=[self.partner])
        self.assertEqual(reg.status, Registration.Status.PENDING)

    def test_register_view(self):
        self.client.force_login(self.user)
        url = reverse("tournaments:register", args=[self.tournament.slug])
        response = self.client.post(url, {"partners": [self.partner.pk], "team_name": "Kołki", "note": ""})
        self.assertRedirects(response, self.tournament.get_absolute_url())
        self.assertTrue(Registration.objects.filter(team_name="Kołki").exists())

    def test_register_view_requires_player_profile(self):
        user = get_user_model().objects.create_user("nowy@example.com", "haslo-12345")
        self.client.force_login(user)
        response = self.client.get(reverse("tournaments:register", args=[self.tournament.slug]))
        self.assertTrue(response.url.startswith(reverse("players:me")))


class TournamentListTests(TestCase):
    def test_upcoming_and_archive(self):
        today = timezone.localdate()
        Tournament.objects.create(name="Przyszły", city="Gdańsk", start_date=today + timedelta(days=3))
        Tournament.objects.create(name="Miniony", city="Gdańsk", start_date=today - timedelta(days=3))
        url = reverse("tournaments:list")
        self.assertContains(self.client.get(url), "Przyszły")
        self.assertNotContains(self.client.get(url), "Miniony")
        self.assertContains(self.client.get(url, {"when": "past"}), "Miniony")
        # HTMX requests get only the results fragment
        partial = self.client.get(url, {"q": "gdańsk"}, headers={"HX-Request": "true"})
        self.assertNotContains(partial, "<html")
