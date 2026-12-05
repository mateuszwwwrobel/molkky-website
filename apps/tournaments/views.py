from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.functions import ExtractYear
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .forms import RegistrationForm, TournamentFilterForm
from .models import Registration, Tournament
from .services import cancel_registration, register_team, team_size_limits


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


def tournament_detail(request, slug):
    tournament = get_object_or_404(Tournament.objects.published().select_related("organizer", "image"), slug=slug)
    registrations = tournament.active_registrations().prefetch_related("players")
    my_registration = None
    player = getattr(request.user, "player", None) if request.user.is_authenticated else None
    if player:
        my_registration = registrations.filter(players=player).first()
    return render(
        request,
        "tournaments/detail.html",
        {
            "tournament": tournament,
            "results": tournament.results.prefetch_related("players"),
            "registrations": registrations,
            "my_registration": my_registration,
            "team_size": team_size_limits(tournament),
        },
    )


@login_required
def tournament_register(request, slug):
    tournament = get_object_or_404(Tournament.objects.published(), slug=slug)
    player = getattr(request.user, "player", None)
    if player is None:
        messages.info(request, _("Create your player profile first, then you can register for tournaments."))
        return redirect(f"{reverse('players:me')}?next={request.path}")
    if not tournament.accepts_registrations:
        messages.error(request, _("Registration for this tournament is closed."))
        return redirect(tournament)

    form = RegistrationForm(request.POST or None, tournament=tournament, captain=player)
    if request.method == "POST" and form.is_valid():
        try:
            registration = register_team(
                tournament=tournament,
                user=request.user,
                captain=player,
                partners=form.cleaned_data.get("partners", []),
                team_name=form.cleaned_data.get("team_name", ""),
                note=form.cleaned_data["note"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            if registration.status == Registration.Status.WAITLIST:
                messages.warning(request, _("The tournament is full – your team is on the waiting list."))
            else:
                messages.success(request, _("Your team is registered. The organizer will confirm the registration."))
            return redirect(tournament)

    selected = form["partners"].value() if "partners" in form.fields else []
    selected_players = form.fields["partners"].queryset.filter(pk__in=selected or []) if selected else []
    return render(
        request,
        "tournaments/register.html",
        {
            "tournament": tournament,
            "form": form,
            "player": player,
            "selected_players": selected_players,
            "team_size": team_size_limits(tournament),
        },
    )


@login_required
@require_POST
def registration_cancel(request, pk):
    registration = get_object_or_404(Registration, pk=pk)
    try:
        cancel_registration(registration, request.user)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, _("Registration cancelled."))
    next_url = request.POST.get("next")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect(registration.tournament)
