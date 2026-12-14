from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.core.db import FEDERATION_DB
from apps.players.models import Membership, Player

from .models import Registration, RegistrationPlayer, Tournament

TEAM_SIZE_LIMITS = {
    Tournament.Format.SINGLES: (1, 1),
    Tournament.Format.DOUBLES: (2, 2),
    Tournament.Format.TRIPLES: (3, 3),
    Tournament.Format.TEAMS: (4, 6),
}


@dataclass
class PlayerEntry:
    first_name: str
    last_name: str
    club_name: str = ""

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def key(self):
        # casefold() in Python, not LOWER() in SQL: SQLite does not lower-case Polish letters.
        return (self.first_name.strip().casefold(), self.last_name.strip().casefold())


def team_size_limits(tournament):
    return TEAM_SIZE_LIMITS[tournament.format]


def team_size_message(tournament):
    minimum, maximum = team_size_limits(tournament)
    if minimum == maximum:
        return ngettext(
            "A team in this tournament has exactly %(n)d player.",
            "A team in this tournament has exactly %(n)d players.",
            minimum,
        ) % {"n": minimum}
    return _("A team in this tournament has %(min)d–%(max)d players.") % {"min": minimum, "max": maximum}


def players_by_name():
    """{(first, last) casefolded: [players]} for the whole register.

    Compared in Python because SQL case-insensitive matching differs between databases
    (SQLite ignores case only for ASCII letters, e.g. "Łukasz" vs "łukasz"). The register
    has at most a few thousand players, so this is cheap.
    """
    index = {}
    for player in Player.objects.only("id", "first_name", "last_name", "slug"):
        index.setdefault(PlayerEntry(player.first_name, player.last_name).key, []).append(player)
    return index


def match_players(entries, year=None):
    """Match the entered names with the player register.

    Returns a list of (player or None, is_member) per entry. The players are trusted to enter
    their own names: a name counts as a member when any player with that name has a membership
    paid for `year`. A registration is linked to a player when the name is unambiguous
    (one player with that name, or one member among namesakes).
    """
    register = players_by_name()
    candidates = [register.get(e.key, []) for e in entries]
    member_ids = set()
    if year is not None:
        member_ids = set(
            Membership.objects.for_year(year)
            .filter(player__in=[p for group in candidates for p in group])
            .values_list("player_id", flat=True)
        )
    matches = []
    for group in candidates:
        members = [p for p in group if p.pk in member_ids]
        if len(members) == 1:
            player = members[0]
        elif len(group) == 1:
            player = group[0]
        else:
            player = None
        matches.append((player, bool(members)))
    return matches


def check_early_registration(tournament, entries, matches):
    """During the members-only window, make sure the team qualifies under the tournament's rule."""
    year = tournament.membership_year
    is_member = [member for _player, member in matches]
    if tournament.early_registration_rule == Tournament.EarlyRule.ONE_MEMBER:
        if not any(is_member):
            raise ValidationError(
                _(
                    "Registration is open only for PFM members now: at least one player needs a membership "
                    "paid for %(year)s. Check the spelling of the names."
                )
                % {"year": year}
            )
        return
    not_members = [entry.full_name for entry, member in zip(entries, is_member) if not member]
    if not_members:
        raise ValidationError(
            _(
                "Registration is open only for PFM members now. We could not find a membership paid for "
                "%(year)s for: %(names)s. Check the spelling of the names."
            )
            % {"year": year, "names": ", ".join(not_members)}
        )


def register_team(*, tournament, players, contact_email, contact_phone="", team_name="", note=""):
    """Register a team for a tournament from the public form.

    `players` is a list of PlayerEntry. Raises ValidationError when registration is closed,
    the team has the wrong size or one of the players is already registered. When the team
    limit is reached the registration lands on the waiting list.
    """
    with transaction.atomic(using=FEDERATION_DB):
        tournament = Tournament.objects.select_for_update().get(pk=tournament.pk)
        phase = tournament.phase
        if phase not in (Tournament.Phase.MEMBERS, Tournament.Phase.OPEN):
            raise ValidationError(_("Registration for this tournament is closed."))

        minimum, maximum = team_size_limits(tournament)
        if not minimum <= len(players) <= maximum:
            raise ValidationError(team_size_message(tournament))

        keys = [p.key for p in players]
        if len(set(keys)) != len(keys):
            raise ValidationError(_("The same player is listed twice."))

        # Compare names in Python: SQLite's LOWER() does not handle Polish letters such as "Ł".
        registered = {
            PlayerEntry(first, last).key
            for first, last in RegistrationPlayer.objects.filter(
                registration__in=tournament.active_registrations()
            ).values_list("first_name", "last_name")
        }
        already = [p.full_name for p in players if p.key in registered]
        if already:
            raise ValidationError(_("Already registered: %(names)s.") % {"names": ", ".join(already)})

        matches = match_players(players, tournament.membership_year)
        if phase == Tournament.Phase.MEMBERS:
            check_early_registration(tournament, players, matches)

        status = Registration.Status.WAITLIST if tournament.spots_left == 0 else Registration.Status.PENDING
        registration = Registration(
            tournament=tournament,
            team_name=team_name.strip(),
            contact_email=contact_email,
            contact_phone=contact_phone.strip(),
            note=note.strip(),
            status=status,
            is_early=phase == Tournament.Phase.MEMBERS,
        )
        registration.players = [
            RegistrationPlayer(
                first_name=p.first_name.strip(),
                last_name=p.last_name.strip(),
                club_name=p.club_name.strip(),
                player=player,
                sort_order=i,
            )
            for i, (p, (player, _member)) in enumerate(zip(players, matches))
        ]
        registration.save()

    send_confirmation(registration)
    return registration


def send_confirmation(registration):
    """E-mail the contact person a summary of the registration."""
    context = {"registration": registration, "tournament": registration.tournament}
    send_mail(
        subject=_("Registration: %(tournament)s") % {"tournament": registration.tournament.name},
        message=render_to_string("tournaments/email/registration_received.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[registration.contact_email],
        fail_silently=True,
    )
