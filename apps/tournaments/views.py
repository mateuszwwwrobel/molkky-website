from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.functions import ExtractYear
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.players.models import Club
from apps.rankings.models import Ranking

from .forms import RegistrationForm, TournamentFilterForm
from .models import Registration, Tournament
from .services import register_team, team_size_message


def tournament_list(request):
    years = (
        Tournament.objects.published()
        .annotate(year=ExtractYear("start_date"))
        .values_list("year", flat=True)
        .distinct()
        .order_by("-year")
    )
    form = TournamentFilterForm(request.GET or None, years=years)
    when = "upcoming"
    tournaments = Tournament.objects.published().select_related("organizer")

    if form.is_valid():
        data = form.cleaned_data
        when = data["when"] or ("past" if data["year"] else "upcoming")
        if data["q"]:
            tournaments = tournaments.filter(Q(name__icontains=data["q"]) | Q(city__icontains=data["q"]))
        if data["category"]:
            tournaments = tournaments.filter(category=data["category"])
        if data["year"]:
            tournaments = tournaments.filter(start_date__year=data["year"])

    today = timezone.localdate()
    if when == "past":
        tournaments = tournaments.filter(start_date__lt=today).order_by("-start_date")
    else:
        tournaments = tournaments.filter(start_date__gte=today).order_by("start_date")

    page = Paginator(tournaments, 12).get_page(request.GET.get("page"))
    context = {"form": form, "page": page, "when": when}
    template = "tournaments/_list_results.html" if request.htmx else "tournaments/list.html"
    return render(request, template, context)


def _registration_context(tournament, form=None, registration=None):
    return {
        "tournament": tournament,
        "form": form or RegistrationForm(tournament=tournament),
        "registration": registration,
        "team_size_message": team_size_message(tournament),
        "club_names": Club.objects.values_list("name", flat=True),
    }


def tournament_detail(request, slug):
    # Images live in the CMS database – never select_related() them from federation models.
    tournament = get_object_or_404(Tournament.objects.published().select_related("organizer"), slug=slug)
    context = {
        "results": tournament.results.prefetch_related("players"),
        "registrations": tournament.active_registrations().prefetch_related("players"),
        **_registration_context(tournament),
    }
    return render(request, "tournaments/detail.html", context)


@require_POST
def tournament_register(request, slug):
    """Public registration form. HTMX swaps the form for the result; without JS we redirect."""
    tournament = get_object_or_404(Tournament.objects.published(), slug=slug)
    form = RegistrationForm(request.POST, tournament=tournament)
    registration = None
    if form.is_valid():
        data = form.cleaned_data
        try:
            registration = register_team(
                tournament=tournament,
                players=data["players"],
                team_name=data.get("team_name", ""),
                contact_email=data["contact_email"],
                contact_phone=data["contact_phone"],
                note=data["note"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)

    if request.htmx:
        return render(request, "tournaments/_registration.html", _registration_context(tournament, form, registration))
    if registration:
        if registration.status == Registration.Status.WAITLIST:
            messages.warning(request, _("The tournament is full – your team is on the waiting list."))
        else:
            messages.success(request, _("Your team is registered. The organizer will confirm the registration."))
        return redirect(tournament)
    context = {
        "results": tournament.results.prefetch_related("players"),
        "registrations": tournament.active_registrations().prefetch_related("players"),
        **_registration_context(tournament, form),
    }
    return render(request, "tournaments/detail.html", context, status=400)


def medals(request):
    from .standings import medal_table

    kind = request.GET.get("rodzaj", "")
    fmt = request.GET.get("format", "")
    context = {
        "table": medal_table(kind, fmt),
        "kind": kind,
        "fmt": fmt,
        "kinds": [
            ("", _("All tournaments")),
            ("championships", _("Polish Championships")),
            ("grand-prix", _("Grand Prix")),
            ("masters", _("Mölkky Masters")),
            ("other", _("Other tournaments")),
        ],
        "formats": [("", _("All formats")), ("singles", _("Singles")), ("teams", _("Teams"))],
        "rankings": Ranking.objects.filter(is_active=True),
    }
    template = "tournaments/_medal_table.html" if request.htmx else "tournaments/medals.html"
    return render(request, template, context)


def grand_prix(request, year=None):
    from .standings import gp_classification, gp_seasons

    seasons = gp_seasons()
    if not seasons:
        raise Http404
    if year is None:
        return redirect("tournaments:grand_prix_season", year=seasons[0])
    if year not in seasons:
        raise Http404
    rounds, table = gp_classification(year)
    return render(
        request,
        "tournaments/grand_prix.html",
        {
            "year": year,
            "seasons": seasons,
            "rounds": rounds,
            "table": table,
            "rankings": Ranking.objects.filter(is_active=True),
        },
    )
