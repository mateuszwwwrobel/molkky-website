"""Fill the database with fictional demo data: CMS pages (PL + EN), clubs, players,
tournaments with results, registrations and rankings.

    python manage.py seed_demo           # on an empty database
    python manage.py seed_demo --reset   # wipe demo data first
"""

import random
from decimal import Decimal
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from wagtail.models import Locale, Page, Site
from wagtail.rich_text import RichText

from apps.content.models import ContactFormField, ContactPage, HomePage, NewsIndexPage, NewsPage, StandardPage
from apps.core.db import FEDERATION_DB
from apps.core.models import SiteSettings
from apps.players.models import Club, Membership, Player
from apps.rankings.models import Ranking
from apps.rankings.services import recalculate_all
from apps.tournaments.models import Registration, RegistrationPlayer, Tournament, TournamentResult

FIRST_NAMES = [
    "Anna", "Piotr", "Katarzyna", "Tomasz", "Magdalena", "Paweł", "Agnieszka", "Michał", "Joanna", "Krzysztof",
    "Monika", "Marcin", "Ewa", "Łukasz", "Aleksandra", "Jakub", "Natalia", "Bartosz", "Karolina", "Mateusz",
    "Zofia", "Wojciech", "Julia", "Grzegorz", "Marta", "Adam", "Weronika", "Kamil", "Dorota", "Szymon",
]
LAST_NAMES = [
    "Nowak", "Kowalski", "Wiśniewski", "Wójcik", "Kowalczyk", "Kamiński", "Lewandowski", "Zieliński", "Szymański",
    "Woźniak", "Dąbrowski", "Kozłowski", "Jankowski", "Mazur", "Kwiatkowski", "Krawczyk", "Piotrowski", "Grabowski",
    "Nowakowski", "Pawłowski", "Michalski", "Król", "Wieczorek", "Jabłoński", "Wróbel", "Majewski", "Olszewski",
]
FEMININE = {"Anna", "Katarzyna", "Magdalena", "Agnieszka", "Joanna", "Monika", "Ewa", "Aleksandra", "Natalia",
            "Karolina", "Zofia", "Julia", "Marta", "Weronika", "Dorota"}

CLUBS = [
    ("Kołki Warszawa", "Warszawa", "mazowieckie", 2017),
    ("Mölkky Kraków", "Kraków", "malopolskie", 2018),
    ("Wrocławskie Rzuty", "Wrocław", "dolnoslaskie", 2019),
    ("Gdańsk Mölkky Club", "Gdańsk", "pomorskie", 2016),
    ("Poznańska Dwunastka", "Poznań", "wielkopolskie", 2020),
    ("Łódzkie Klocki", "Łódź", "lodzkie", 2021),
    ("Lubelski Klub Mölkky", "Lublin", "lubelskie", 2022),
    ("Szczecińska Pięćdziesiątka", "Szczecin", "zachodniopomorskie", 2023),
]
TEAM_WORDS_A = ["Szybkie", "Drewniane", "Leśne", "Dzikie", "Wesołe", "Celne", "Nocne", "Bałtyckie", "Górskie"]
TEAM_WORDS_B = ["Kołki", "Rzuty", "Dwunastki", "Klocki", "Pięćdziesiątki", "Brzozy", "Skittle", "Wilki"]

PAST_TOURNAMENTS = [
    ("Mistrzostwa Polski Mölkky", "Warszawa", "Park Skaryszewski", "championship", "doubles"),
    ("Puchar Bałtyku", "Gdańsk", "Plaża Brzeźno", "cup", "doubles"),
    ("Krakowski Turniej Wiosenny", "Kraków", "Błonia", "ranking", "doubles"),
    ("Wrocław Mölkky Open", "Wrocław", "Park Szczytnicki", "international", "doubles"),
    ("Grand Prix Poznania", "Poznań", "Cytadela", "ranking", "singles"),
    ("Łódzka Trójka", "Łódź", "Park Źródliska", "ranking", "triples"),
    ("Turniej Lubelski", "Lublin", "Ogród Saski", "ranking", "doubles"),
    ("Szczecin Summer Cup", "Szczecin", "Jasne Błonia", "cup", "doubles"),
    ("Jesienny Turniej Rankingowy", "Warszawa", "Pole Mokotowskie", "ranking", "singles"),
    ("Mikołajkowy Turniej Towarzyski", "Kraków", "Hala Com-Com Zone", "friendly", "doubles"),
]
UPCOMING_TOURNAMENTS = [
    ("Zimowy Puchar Halowy", "Warszawa", "Hala Koło", "cup", "doubles", True),
    ("Noworoczny Turniej Rankingowy", "Poznań", "Hala Arena", "ranking", "singles", True),
    ("Wrocławskie Grand Prix Zimowe", "Wrocław", "Hala Orbita", "ranking", "triples", True),
    ("Gdańsk Mölkky Masters", "Gdańsk", "AmberExpo", "international", "doubles", False),
    ("Wiosenne Otwarcie Sezonu", "Kraków", "Park Jordana", "ranking", "doubles", False),
]

LOREM_PL = (
    "<p>Mölkky to fińska gra plenerowa, w której drewnianym kijem (mölkky) przewraca się ponumerowane kołki. "
    "Jest prosta do nauczenia, a jednocześnie wymaga precyzji i taktyki – dlatego gra w nią cała rodzina, "
    "a najlepsi rywalizują na mistrzostwach świata.</p>"
)
LOREM_EN = (
    "<p>Mölkky is a Finnish outdoor game in which you knock over numbered wooden pins with a throwing stick "
    "(the mölkky). It is easy to learn yet demands precision and tactics – families play it in parks, "
    "and the best players compete at the World Championships.</p>"
)

RULES_PL = [
    ("heading", {"text": "Przygotowanie", "anchor": "przygotowanie"}),
    ("paragraph", RichText(
        "<p>Dwanaście ponumerowanych kołków ustawia się ciasno w formacji przypominającej kręgle: "
        "1 i 2 z przodu, potem 3–10–4, 5–11–12–6 i 7–9–8 z tyłu. Gracze rzucają z linii oddalonej o 3–4 metry.</p>"
    )),
    ("heading", {"text": "Punktacja", "anchor": "punktacja"}),
    ("paragraph", RichText(
        "<ul><li><b>Jeden przewrócony kołek</b> – tyle punktów, ile wynosi jego numer.</li>"
        "<li><b>Kilka przewróconych kołków</b> – tyle punktów, ile kołków upadło.</li>"
        "<li>Po każdym rzucie kołki ustawia się pionowo w miejscu, w którym upadły.</li></ul>"
    )),
    ("heading", {"text": "Zasada 50 punktów", "anchor": "50-punktow"}),
    ("paragraph", RichText(
        "<p>Wygrywa ten, kto pierwszy zdobędzie <b>dokładnie 50 punktów</b>. "
        "Przekroczenie 50 cofa wynik do 25 punktów.</p>"
    )),
    ("heading", {"text": "Trzy pudła", "anchor": "trzy-pudla"}),
    ("paragraph", RichText("<p>Gracz, który trzy razy z rzędu nie przewróci żadnego kołka, odpada z gry.</p>")),
    ("cta", {"title": "Chcesz spróbować?", "text": "Znajdź klub w swojej okolicy i przyjdź na trening.",
             "button_text": "Zobacz kluby", "page": None, "url": "/kluby/"}),
]
RULES_EN = [
    ("heading", {"text": "Setup", "anchor": "setup"}),
    ("paragraph", RichText(
        "<p>Twelve numbered pins are placed tightly together in a formation: 1 and 2 at the front, then "
        "3–10–4, 5–11–12–6 and 7–9–8 at the back. Players throw from a line 3–4 metres away.</p>"
    )),
    ("heading", {"text": "Scoring", "anchor": "scoring"}),
    ("paragraph", RichText(
        "<ul><li><b>One pin knocked over</b> – you score the number on the pin.</li>"
        "<li><b>Several pins knocked over</b> – you score the number of pins that fell.</li>"
        "<li>After each throw the pins are stood up where they landed.</li></ul>"
    )),
    ("heading", {"text": "Exactly 50 points", "anchor": "50-points"}),
    ("paragraph", RichText(
        "<p>The first to reach <b>exactly 50 points</b> wins. Going over 50 drops your score back to 25.</p>"
    )),
    ("heading", {"text": "Three misses", "anchor": "three-misses"}),
    ("paragraph", RichText("<p>A player who misses all pins three times in a row is out of the game.</p>")),
    ("cta", {"title": "Want to try?", "text": "Find a club near you and join a training session.",
             "button_text": "See clubs", "page": None, "url": "/en/clubs/"}),
]

NEWS = [
    ("Podsumowanie sezonu 2026", "Season 2026 summary",
     "Rekordowa liczba turniejów i zawodników – zobacz, jak wyglądał mijający sezon.",
     "A record number of tournaments and players – here is how the season went."),
    ("Kadra narodowa na Mistrzostwach Świata", "National team at the World Championships",
     "Nasza reprezentacja wróciła z mistrzostw z dwoma medalami.",
     "Our team came back from the championships with two medals."),
    ("Nowe zasady rankingu od 2027 roku", "New ranking rules from 2027",
     "Zarząd PFM przyjął zmiany w regulaminie rankingu. Najważniejsze punkty w skrócie.",
     "The PFM board adopted changes to the ranking rules. The key points in brief."),
    ("Ruszyły zapisy na Zimowy Puchar Halowy", "Registration open for the Winter Indoor Cup",
     "Zapisy prowadzimy po raz pierwszy przez stronę – wystarczy założyć konto zawodnika.",
     "For the first time you can register on the website – just create a player account."),
    ("Szkolenie sędziów w Krakowie", "Referee training in Kraków",
     "Zapraszamy na bezpłatne szkolenie dla przyszłych sędziów turniejowych.",
     "Join a free training session for future tournament referees."),
]


class Command(BaseCommand):
    help = "Create fictional demo content (pages in PL/EN, clubs, players, tournaments, rankings)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo data first.")
        parser.add_argument("--seed", type=int, default=12, help="Random seed (default 12).")
        parser.add_argument(
            "--no-users",
            action="store_true",
            help="Skip the demo accounts (admin/admin…). Use on a public server; create accounts with createsuperuser.",
        )

    def handle(self, *args, **options):
        # Two databases (CMS + federation) – keep both in one all-or-nothing block.
        with transaction.atomic(), transaction.atomic(using=FEDERATION_DB):
            self.run(**options)

    def run(self, *, reset, seed, no_users=False, **options):
        self.rng = random.Random(seed)
        if reset:
            self.reset()
        elif Player.objects.exists() or HomePage.objects.exists():
            raise CommandError("The database already has data. Use --reset to replace it.")

        self.today = timezone.localdate()
        self.pl = Locale.objects.get_or_create(language_code="pl")[0]
        self.en = Locale.objects.get_or_create(language_code="en")[0]

        clubs = self.create_clubs()
        players = self.create_players(clubs)
        self.members = self.create_memberships(players)
        rankings = self.create_rankings()
        self.create_past_tournaments(players, clubs, rankings)
        self.create_upcoming_tournaments(players, clubs, rankings)
        # Calculate rankings before and after the latest tournament, so the demo shows movement arrows.
        latest = Tournament.objects.past().first()
        Tournament.objects.filter(pk=latest.pk).update(is_published=False)
        recalculate_all()
        Tournament.objects.filter(pk=latest.pk).update(is_published=True)
        recalculate_all()
        self.create_pages()
        if not no_users:
            self.create_users()
        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready: {len(clubs)} clubs, {len(players)} players, "
            f"{Tournament.objects.count()} tournaments, {Ranking.objects.count()} rankings."
        ))
        if not no_users:
            self.stdout.write("CMS (/admin/): admin@example.com / admin  (superuser)")
            self.stdout.write("              zarzad@example.com / zarzad2026  (group \"Zarząd PFM\")")

    # ------------------------------------------------------------------ helpers
    def reset(self):
        Registration.objects.all().delete()
        Tournament.objects.all().delete()
        Ranking.objects.all().delete()
        Player.objects.all().delete()
        Club.objects.all().delete()
        get_user_model().objects.filter(email__in=["admin@example.com", "zarzad@example.com"]).delete()
        for page in Page.objects.filter(depth=2):
            page.delete()

    def team_name(self):
        return f"{self.rng.choice(TEAM_WORDS_A)} {self.rng.choice(TEAM_WORDS_B)}"

    # ------------------------------------------------------------------ federation data
    def create_clubs(self):
        clubs = []
        for name, city, voivodeship, founded in CLUBS:
            clubs.append(Club.objects.create(
                name=name, city=city, voivodeship=voivodeship, founded_year=founded,
                description=f"<p>{name} – klub Mölkky z miasta {city}. Treningi w każdą sobotę, "
                            f"nowe osoby zawsze mile widziane!</p>",
                email=f"kontakt@{name.split()[0].lower()}.example.com",
            ))
        return clubs

    def create_players(self, clubs):
        players, used = [], set()
        while len(players) < 64:
            first, last = self.rng.choice(FIRST_NAMES), self.rng.choice(LAST_NAMES)
            if first in FEMININE and last.endswith("ski"):
                last = last[:-1] + "a"
            if (first, last) in used:
                continue
            used.add((first, last))
            club = self.rng.choice(clubs) if self.rng.random() < 0.85 else None
            players.append(Player.objects.create(
                first_name=first, last_name=last, club=club, city=club.city if club else "Warszawa",
                is_national_team=len(players) < 8,
            ))
        return players

    def create_memberships(self, players):
        """About two thirds of the players paid this year's fee; most of them already paid next year's.

        Returns {year: set of player ids}."""
        members = {self.today.year: set(), self.today.year + 1: set()}
        for player in players:
            if self.rng.random() < 0.65:
                Membership.objects.create(player=player, year=self.today.year, amount=100,
                                          paid_on=self.today.replace(month=1, day=15))
                members[self.today.year].add(player.pk)
                if self.rng.random() < 0.7:
                    Membership.objects.create(player=player, year=self.today.year + 1, amount=120,
                                              paid_on=self.today - timedelta(days=self.rng.randint(1, 20)))
                    members[self.today.year + 1].add(player.pk)
        return members

    def create_rankings(self):
        main = Ranking.objects.create(
            name=f"Polski Ranking Mölkky {self.today.year}", season=self.today.year, sort_order=0,
            description="Ranking indywidualny według zasad PFM (dane demonstracyjne).",
        )
        masters = Ranking.objects.create(
            name=f"Road to Masters {self.today.year}", season=self.today.year, sort_order=1,
            description="Ranking sezonowy – 16 najlepszych awansuje do turnieju Mölkky Masters.",
        )
        return {"main": main, "masters": masters}

    def make_teams(self, players, size, count):
        pool = self.rng.sample(players, min(len(players), size * count))
        return [pool[i:i + size] for i in range(0, len(pool) - size + 1, size)]

    def create_past_tournaments(self, players, clubs, rankings):
        multipliers = {"championship": Decimal("1.5"), "ranking": Decimal("1.0")}
        for i, (name, city, venue, category, fmt) in enumerate(PAST_TOURNAMENTS):
            start = self.today - timedelta(days=21 + i * 24)
            tournament = Tournament.objects.create(
                name=name, city=city, venue=venue, category=category, format=fmt, start_date=start,
                short_name=f"{''.join(w[0] for w in name.split() if w[0].isupper())[:5]} {start:%Y}",
                ranking_multiplier=multipliers.get(category, Decimal("0.5")),
                organizer=next((c for c in clubs if c.city == city), None),
                description=LOREM_PL, entry_fee="40 zł / os.",
            )
            if category != "friendly":
                tournament.rankings.add(rankings["main"])
                if i % 2 == 0:
                    tournament.rankings.add(rankings["masters"])
                tournament.save()  # ParentalManyToManyField is written on save()
            size = Tournament.TEAM_SIZES[fmt]
            teams = self.make_teams(players, size, self.rng.randint(10, 16) if size > 1 else self.rng.randint(16, 28))
            for position, team in enumerate(teams, start=1):
                result = TournamentResult.objects.create(
                    tournament=tournament, position=position, team_name=self.team_name() if size > 1 else "",
                )
                result.players.set(team)
                result.save()

    def create_upcoming_tournaments(self, players, clubs, rankings):
        now = timezone.now()
        # Registration windows: 0 – open for everyone, 1 – members only right now,
        # 2 – members' window starts in 10 days (rule: one member per team), others – no online registration.
        windows = {
            0: {},
            1: {"members_registration_opens": now - timedelta(days=2), "registration_opens": now + timedelta(days=5)},
            2: {"members_registration_opens": now + timedelta(days=10), "registration_opens": now + timedelta(days=20),
                "early_registration_rule": Tournament.EarlyRule.ONE_MEMBER},
        }
        for i, (name, city, venue, category, fmt, open_) in enumerate(UPCOMING_TOURNAMENTS):
            start = self.today + timedelta(days=12 + i * 30)
            tournament = Tournament.objects.create(
                name=name, city=city, venue=venue, category=category, format=fmt, start_date=start,
                organizer=next((c for c in clubs if c.city == city), None),
                description=LOREM_PL, entry_fee="50 zł / os.", registration_open=open_,
                registration_deadline=timezone.now() + timedelta(days=9 + i * 30) if open_ else None,
                max_teams=24 if open_ else None,
                **windows.get(i, {}),
            )
            if category in ("ranking", "championship"):
                tournament.rankings.add(rankings["main"])
                tournament.save()
            phase = tournament.phase
            if phase not in (Tournament.Phase.OPEN, Tournament.Phase.MEMBERS):
                continue
            pool = players[8:]
            if phase == Tournament.Phase.MEMBERS:
                pool = [p for p in players if p.pk in self.members.get(tournament.membership_year, set())]
            size = Tournament.TEAM_SIZES[fmt]
            for j, team in enumerate(self.make_teams(pool, size, self.rng.randint(3, 9))):
                reg = Registration(
                    tournament=tournament, team_name=self.team_name() if size > 1 else "",
                    contact_email=f"druzyna{j + 1}@example.com", is_early=phase == Tournament.Phase.MEMBERS,
                    status=Registration.Status.CONFIRMED if j % 3 else Registration.Status.PENDING,
                )
                reg.players = [
                    RegistrationPlayer(first_name=p.first_name, last_name=p.last_name,
                                       club_name=p.club.name if p.club else "", player=p, sort_order=k)
                    for k, p in enumerate(team)
                ]
                reg.save()

    # ------------------------------------------------------------------ CMS pages
    def publish(self, page):
        page.save_revision().publish()
        return page

    def create_pages(self):
        root = Page.get_first_root_node()
        home = root.add_child(instance=HomePage(
            title="Strona główna", slug="pl", locale=self.pl,
            hero_title="Rzuć, przewróć, zdobądź dokładnie 50!",
            hero_text="Polska Federacja Mölkky zrzesza kluby i zawodników z całego kraju. "
                      "Organizujemy turnieje, prowadzimy ranking i reprezentację narodową.",
            body=[("paragraph", RichText("<h3>Czym jest Mölkky?</h3>" + LOREM_PL))],
        ))
        site = Site.objects.filter(is_default_site=True).first()
        if site:
            old_root = site.root_page
            site.root_page, site.site_name = home, "Polska Federacja Mölkky"
            site.save()
            if old_root.depth == 2 and old_root.pk != home.pk:
                old_root.delete()
        else:
            Site.objects.create(hostname="localhost", root_page=home, is_default_site=True,
                                site_name="Polska Federacja Mölkky")

        SiteSettings.objects.update_or_create(site=Site.objects.get(is_default_site=True), defaults={
            "contact_email": "kontakt@example.com", "phone": "+48 600 000 000",
            "address": "Polska Federacja Mölkky\nul. Przykładowa 12\n00-001 Warszawa",
            "facebook_url": "https://www.facebook.com/", "instagram_url": "https://www.instagram.com/",
            "youtube_url": "https://www.youtube.com/",
        })

        news_index = home.add_child(instance=NewsIndexPage(
            title="Aktualności", slug="aktualnosci", show_in_menus=True, locale=self.pl,
            intro="Wiadomości z życia federacji, turniejów i kadry narodowej."))
        news_pages = []
        for i, (title_pl, _title_en, intro_pl, _intro_en) in enumerate(NEWS):
            news_pages.append(news_index.add_child(instance=NewsPage(
                title=title_pl, intro=intro_pl, date=self.today - timedelta(days=4 + i * 11), locale=self.pl,
                body=[("paragraph", RichText(LOREM_PL * 2)),
                      ("quote", {"text": "Mölkky łączy pokolenia – na turniejach grają razem dziadkowie i wnuki.",
                                 "author": "Zarząd PFM"})],
            )))

        about = home.add_child(instance=StandardPage(
            title="O PFM", slug="o-pfm", show_in_menus=True, locale=self.pl,
            intro="Polska Federacja Mölkky rozwija i promuje Mölkky w Polsce.",
            body=[("paragraph", RichText(LOREM_PL)),
                  ("cards", {"cards": [
                      {"image": None, "title": "Turnieje", "text": RichText("<p>Organizujemy cykl turniejów rankingowych.</p>")},
                      {"image": None, "title": "Ranking", "text": RichText("<p>Prowadzimy oficjalny ranking zawodników.</p>")},
                      {"image": None, "title": "Kadra", "text": RichText("<p>Wysyłamy reprezentację na mistrzostwa świata.</p>")},
                      {"image": None, "title": "Kluby", "text": RichText("<p>Wspieramy powstawanie nowych klubów.</p>")},
                  ]})]))
        join = about.add_child(instance=StandardPage(
            title="Dołącz do PFM!", slug="dolacz-do-pfm", locale=self.pl,
            intro="Zostań członkiem federacji – jako zawodnik albo jako klub.",
            body=[("paragraph", RichText("<ol><li>Załóż konto na stronie.</li><li>Uzupełnij profil zawodnika.</li>"
                                         "<li>Opłać składkę członkowską.</li></ol>"))]))
        rules = home.add_child(instance=StandardPage(
            title="Zasady gry", slug="zasady-gry", show_in_menus=True, locale=self.pl,
            intro="Mölkky da się nauczyć w pięć minut. Oto najważniejsze zasady.", body=RULES_PL))
        team = home.add_child(instance=StandardPage(
            title="Kadra narodowa", slug="kadra-narodowa", show_in_menus=True, locale=self.pl,
            intro="Reprezentacja Polski w Mölkky.", body=[("paragraph", RichText(LOREM_PL))]))
        library = home.add_child(instance=StandardPage(
            title="Mölkkoteka", slug="molkkoteka", show_in_menus=True, locale=self.pl,
            intro="Materiały o Mölkky: regulaminy, filmy i artykuły.", body=[("paragraph", RichText(LOREM_PL))]))
        contact = home.add_child(instance=ContactPage(
            title="Kontakt", slug="kontakt", show_in_menus=True, locale=self.pl,
            intro="<p>Masz pytanie? Napisz do nas.</p>", thank_you_text="<p>Dziękujemy! Odpowiemy wkrótce.</p>",
            to_address="kontakt@example.com", from_address="no-reply@example.com", subject="Wiadomość ze strony"))
        for i, (label, ftype) in enumerate([("Imię i nazwisko", "singleline"), ("E-mail", "email"),
                                            ("Wiadomość", "multiline")]):
            ContactFormField.objects.create(page=contact, sort_order=i, label=label, field_type=ftype, required=True)

        for page in [home, news_index, *news_pages, about, join, rules, team, library, contact]:
            self.publish(page)

        self.create_english_pages(home, news_index, news_pages, about, join, rules, team, library, contact)

    def translate(self, page, **fields):
        copy = page.copy_for_translation(self.en, copy_parents=True).specific
        for name, value in fields.items():
            setattr(copy, name, value)
        copy.save()
        return self.publish(copy)

    def create_english_pages(self, home, news_index, news_pages, about, join, rules, team, library, contact):
        self.translate(home, title="Home", slug="en", hero_title="Throw, topple, score exactly 50!",
                       hero_text="The Polish Mölkky Federation brings together clubs and players from all over "
                                 "the country. We run tournaments, the national ranking and the national team.",
                       body=[("paragraph", RichText("<h3>What is Mölkky?</h3>" + LOREM_EN))])
        self.translate(news_index, title="News", slug="news",
                       intro="News about the federation, tournaments and the national team.")
        for page, (_pl, title_en, _ipl, intro_en) in zip(news_pages, NEWS):
            self.translate(page, title=title_en, slug=page.slug, intro=intro_en,
                           body=[("paragraph", RichText(LOREM_EN * 2))])
        self.translate(about, title="About PFM", slug="about",
                       intro="The Polish Mölkky Federation develops and promotes Mölkky in Poland.",
                       body=[("paragraph", RichText(LOREM_EN))])
        self.translate(join, title="Join PFM!", slug="join",
                       intro="Become a member of the federation – as a player or as a club.",
                       body=[("paragraph", RichText("<ol><li>Create an account.</li><li>Fill in your player "
                                                    "profile.</li><li>Pay the membership fee.</li></ol>"))])
        self.translate(rules, title="Rules", slug="rules",
                       intro="You can learn Mölkky in five minutes. Here are the key rules.", body=RULES_EN)
        self.translate(team, title="National team", slug="national-team", intro="The Polish national Mölkky team.",
                       body=[("paragraph", RichText(LOREM_EN))])
        self.translate(library, title="Mölkkoteka", slug="molkkoteka",
                       intro="Mölkky resources: rules, videos and articles.", body=[("paragraph", RichText(LOREM_EN))])
        en_contact = self.translate(contact, title="Contact", slug="contact",
                                    intro="<p>Have a question? Write to us.</p>",
                                    thank_you_text="<p>Thank you! We will get back to you soon.</p>",
                                    subject="Message from the website")
        for field, label in zip(en_contact.form_fields.all(), ["Full name", "E-mail", "Message"]):
            field.label = label
            field.save()

    # ------------------------------------------------------------------ users
    def create_users(self):
        """Accounts are only for federation board members (CMS editors)."""
        call_command("setup_board_group", verbosity=0)
        User = get_user_model()
        User.objects.create_superuser("admin@example.com", "admin", first_name="Admin")
        board_member = User.objects.create_user(
            "zarzad@example.com", "zarzad2026", first_name="Członek", last_name="Zarządu"
        )
        board_member.groups.add(Group.objects.get(name="Zarząd PFM"))
