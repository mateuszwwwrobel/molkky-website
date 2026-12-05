from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _

from apps.tournaments.models import Registration, Tournament

from .forms import PlayerProfileForm
from .models import Club, Player


def _search_players(query):
    players = Player.objects.select_related("club")
    for term in query.split():
        players = players.filter(Q(first_name__icontains=term) | Q(last_name__icontains=term))
    return players


def player_list(request):
    query = request.GET.get("q", "").strip()
    players = _search_players(query).filter(is_public=True)
    club = request.GET.get("club")
    if club:
        players = players.filter(club__slug=club)
    page = Paginator(players, 30).get_page(request.GET.get("page"))
    context = {"page": page, "q": query, "club": club, "clubs": Club.objects.all()}
    template = "players/_player_rows.html" if request.htmx else "players/player_list.html"
    return render(request, template, context)


def player_detail(request, slug):
    player = get_object_or_404(Player.objects.select_related("club", "photo"), slug=slug)
    if not player.is_public and player.user_id != request.user.pk:
        return render(request, "players/player_hidden.html", {"player": player}, status=404)
    results = player.results.select_related("tournament").order_by("-tournament__start_date")
    return render(
        request,
        "players/player_detail.html",
        {
            "player": player,
            "results": results,
            "ranking_entries": player.ranking_entries.select_related("ranking").filter(ranking__is_active=True),
            "medals": results.filter(position__lte=3).count(),
        },
    )


def player_search(request):
    """HTMX endpoint for the teammate picker on the registration form."""
    query = request.GET.get("q", "").strip()
    players = _search_players(query)[:10] if len(query) >= 2 else []
    exclude = request.GET.getlist("exclude") + request.GET.getlist("partners")
    if players and exclude:
        players = [p for p in players if str(p.pk) not in exclude]
    return render(request, "players/_search_results.html", {"players": players, "q": query})


def club_list(request):
    clubs = Club.objects.annotate(player_count=Count("players")).select_related("logo")
    return render(request, "players/club_list.html", {"clubs": clubs})


def club_detail(request, slug):
    club = get_object_or_404(Club.objects.select_related("logo"), slug=slug)
    return render(
        request,
        "players/club_detail.html",
        {
            "club": club,
            "players": club.players.filter(is_public=True),
            "tournaments": Tournament.objects.published().filter(organizer=club).order_by("-start_date")[:10],
        },
    )


@login_required
def me(request):
    """The logged-in user's dashboard: create/edit the player profile and see registrations."""
    player = getattr(request.user, "player", None)
    form = PlayerProfileForm(request.POST or None, instance=player)
    if request.method == "POST" and form.is_valid():
        created = player is None
        player = form.save(commit=False)
        player.user = request.user
        player.save()
        messages.success(request, _("Profile created.") if created else _("Profile saved."))
        next_url = request.GET.get("next")
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            return redirect(next_url)
        return redirect("players:me")

    registrations = []
    if player:
        registrations = (
            Registration.objects.filter(players=player)
            .exclude(status=Registration.Status.CANCELLED)
            .select_related("tournament")
            .prefetch_related("players")
            .order_by("-tournament__start_date")
        )
    return render(request, "players/me.html", {"form": form, "player": player, "registrations": registrations})
