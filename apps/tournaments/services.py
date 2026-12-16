from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.db import transaction
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy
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


RECEIVED = ("registration_received", _lazy("Registration: %(tournament)s"))
# E-mail sent when the organizers change the status to … (none when set back to "pending").
STATUS_EMAILS = {
    Registration.Status.CONFIRMED: ("registration_confirmed", _lazy("Registration confirmed: %(tournament)s")),
    Registration.Status.WAITLIST: ("registration_waitlist", _lazy("Waiting list: %(tournament)s")),
    Registration.Status.CANCELLED: ("registration_cancelled", _lazy("Registration cancelled: %(tournament)s")),
}
PROMOTED = ("registration_promoted", _lazy("A place for you: %(tournament)s"))


def _send(registration, email):
    """E-mail the contact person (replies go to REGISTRATION_REPLY_TO, the organizers' mailbox)."""
    template, subject = email
    tournament = registration.tournament
    context = {"registration": registration, "tournament": tournament, "site_url": settings.WAGTAILADMIN_BASE_URL}
    EmailMessage(
        subject=str(subject) % {"tournament": tournament.name},
        body=render_to_string(f"tournaments/email/{template}.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[registration.contact_email],
        reply_to=[settings.REGISTRATION_REPLY_TO] if settings.REGISTRATION_REPLY_TO else None,
    ).send(fail_silently=True)


def send_confirmation(registration):
    """E-mail the contact person a summary of the registration and tell the organizers about it."""
    _send(registration, RECEIVED)
    if settings.REGISTRATION_NOTIFY_EMAILS:
        context = {"registration": registration, "tournament": registration.tournament}
        EmailMessage(
            subject=_("New registration: %(team)s – %(tournament)s")
            % {"team": registration.display_name, "tournament": registration.tournament.name},
            body=render_to_string("tournaments/email/registration_new_admin.txt", context),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=settings.REGISTRATION_NOTIFY_EMAILS,
            reply_to=[registration.contact_email],
        ).send(fail_silently=True)


def change_status(registrations, status, notify=True):
    """Set the status of registrations (from the CMS) and e-mail the teams whose status changed.

    When places free up (a team is cancelled), teams from the waiting list move up in the order
    they registered. Returns (changed, moved up from the waiting list).
    """
    changed = []
    with transaction.atomic(using=FEDERATION_DB):
        for registration in registrations:
            if registration.status != status:
                registration.status = status
                registration.save(update_fields=["status"])
                changed.append(registration)
        promoted = []
        for tournament in Tournament.objects.filter(pk__in={r.tournament_id for r in changed}):
            promoted += promote_waitlist(tournament)
    if notify:
        for registration in changed:
            if registration.status in STATUS_EMAILS:
                _send(registration, STATUS_EMAILS[registration.status])
        for registration in promoted:
            _send(registration, PROMOTED)
    return changed, promoted


def promote_waitlist(tournament):
    """Move teams from the waiting list to the free places, oldest first."""
    waiting = tournament.registrations.filter(status=Registration.Status.WAITLIST).order_by("created_at")
    promoted = list(waiting if tournament.max_teams is None else waiting[: tournament.spots_left])
    for registration in promoted:
        registration.status = Registration.Status.PENDING
        registration.save(update_fields=["status"])
    return promoted
