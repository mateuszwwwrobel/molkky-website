from datetime import date

from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from apps.rankings.models import RankingScore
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


def player_history(player):
    """Tournaments known only from imported ranking points, with the place worked out from the points.

    The same tournament may appear in several rankings (e.g. PRM and Road to Masters) – it is
    listed once. Tournaments with entered results are shown from the results instead.
    """
    scores = (
        RankingScore.objects.filter(player=player, column__tournament__isnull=True)
        .select_related("column")
        .order_by("column__ranking__sort_order", "-column__sort_order")  # main ranking first, newest first
    )
    history, seen = [], set()
    for score in scores:
        column = score.column
        if column.code in seen:
            continue
        seen.add(column.code)
        places = column.places_for(score.points)
        first, last = places or (None, None)
        history.append(
            {
                "code": column.code,
                "date": column.played_on,
                "title": column.title,
                "points": score.points,
                "first": first,
                "last": last,
                "podium": places is not None and last is not None and last <= 3,
            }
        )
    history.sort(key=lambda h: h["date"] or date.min, reverse=True)
    return history


def molkkoteka_url(player):
    """Link to the player's full statistics in the Mölkkoteka (if the page exists)."""
    from urllib.parse import urlencode

    from django.utils.translation import get_language
    from wagtail.models import Locale

    from apps.content.models import MolkkotekaPage

    pages = MolkkotekaPage.objects.live()
    page = pages.filter(locale=Locale.objects.filter(language_code=get_language()).first()).first() or pages.first()
    if page is None:
        return None
    return f"{page.url}?{urlencode({'tab': 'player', 'zawodnik': player.full_name})}"


def player_detail(request, slug):
    player = get_object_or_404(Player.objects.select_related("club", "stats"), slug=slug)
    if not player.is_public:
        return render(request, "players/player_hidden.html", {"player": player}, status=404)
    results = list(player.results.select_related("tournament").order_by("-tournament__start_date"))
    history = player_history(player)
    return render(
        request,
        "players/player_detail.html",
        {
            "player": player,
            "results": results,
            "history": history,
            "tournament_count": len(results) + len(history),
            "ranking_entries": player.ranking_entries.select_related("ranking").filter(ranking__is_active=True),
            "medals": sum(1 for r in results if r.position <= 3) + sum(1 for h in history if h["podium"]),
            "is_member": player.is_member(),
            "stats": getattr(player, "stats", None),
            "molkkoteka_url": molkkoteka_url(player),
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
