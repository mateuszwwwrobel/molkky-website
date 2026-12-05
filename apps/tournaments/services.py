from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from .models import Registration, Tournament

TEAM_SIZE_LIMITS = {
    Tournament.Format.SINGLES: (1, 1),
    Tournament.Format.DOUBLES: (2, 2),
    Tournament.Format.TRIPLES: (3, 3),
    Tournament.Format.TEAMS: (4, 6),
}


def team_size_limits(tournament):
    return TEAM_SIZE_LIMITS[tournament.format]


@transaction.atomic
def register_team(*, tournament, user, captain, partners, team_name="", note=""):
    """Register a team (captain + partners) for a tournament.

    Raises ValidationError when registration is closed, the team has the wrong size
    or one of the players is already registered. Returns the new Registration;
    when the team limit is reached it lands on the waiting list.
    """
    tournament = Tournament.objects.select_for_update().get(pk=tournament.pk)
    if not tournament.accepts_registrations:
        raise ValidationError(_("Registration for this tournament is closed."))

    players = [captain, *[p for p in partners if p.pk != captain.pk]]
    minimum, maximum = team_size_limits(tournament)
    if not minimum <= len(players) <= maximum:
        if minimum == maximum:
            message = ngettext(
                "A team in this tournament has exactly %(n)d player.",
                "A team in this tournament has exactly %(n)d players.",
                minimum,
            ) % {"n": minimum}
        else:
            message = _("A team in this tournament has %(min)d–%(max)d players.") % {"min": minimum, "max": maximum}
        raise ValidationError(message)

    registered_ids = set(
        tournament.active_registrations().values_list("players__pk", flat=True)
    )
    already = sorted(p.full_name for p in players if p.pk in registered_ids)
    if already:
        raise ValidationError(_("Already registered: %(names)s.") % {"names": ", ".join(already)})

    status = Registration.Status.PENDING
    if tournament.spots_left == 0:
        status = Registration.Status.WAITLIST

    registration = Registration.objects.create(
        tournament=tournament, team_name=team_name, registered_by=user, status=status, note=note
    )
    registration.players.set(players)
    return registration


def cancel_registration(registration, user):
    if registration.registered_by_id != user.pk and not registration.players.filter(user=user).exists():
        raise ValidationError(_("You cannot cancel this registration."))
    if not registration.tournament.is_upcoming:
        raise ValidationError(_("The tournament has already taken place."))
    registration.status = Registration.Status.CANCELLED
    registration.save(update_fields=["status"])
