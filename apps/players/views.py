from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from apps.tournaments.models import Tournament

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
    player = get_object_or_404(Player.objects.select_related("club"), slug=slug)
    if not player.is_public:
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
            "is_member": player.is_member(),
            "year": timezone.localdate().year,
        },
    )


def club_list(request):
    clubs = Club.objects.annotate(player_count=Count("players"))
    return render(request, "players/club_list.html", {"clubs": clubs})


def club_detail(request, slug):
    club = get_object_or_404(Club.objects.all(), slug=slug)
    return render(
        request,
        "players/club_detail.html",
        {
            "club": club,
            "players": club.players.filter(is_public=True),
            "tournaments": Tournament.objects.published().filter(organizer=club).order_by("-start_date")[:10],
        },
    )
