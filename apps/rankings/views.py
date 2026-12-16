from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .models import Ranking


def show_movement(ranking):
    """Show the movement column only when the last update moved somebody.

    Rankings without history (e.g. just imported) would otherwise show "new" or "–" everywhere.
    """
    moves = list(ranking.entries.values_list("position", "previous_position"))
    has_history = any(prev is not None for _pos, prev in moves)
    return has_history and any(prev is None or prev != pos for pos, prev in moves)


def ranking_index(request):
    ranking = Ranking.objects.filter(is_active=True).first()
    if ranking:
        return redirect(ranking)
    return render(request, "rankings/detail.html", {"ranking": None, "rankings": []})


def ranking_detail(request, slug):
    ranking = get_object_or_404(Ranking, slug=slug, is_active=True)
    entries = ranking.entries.select_related("player__club").prefetch_related("scores")
    query = request.GET.get("q", "").strip()
    for term in query.split():
        entries = entries.filter(Q(player__first_name__icontains=term) | Q(player__last_name__icontains=term))
    columns = list(ranking.columns.all())
    entries = list(entries)
    for entry in entries:
        by_column = {score.column_id: score.points for score in entry.scores.all()}
        entry.column_points = [by_column.get(column.pk) for column in columns]
    context = {
        "ranking": ranking,
        "rankings": Ranking.objects.filter(is_active=True),
        "entries": entries,
        "columns": columns,
        "show_movement": show_movement(ranking),
        "q": query,
    }
    template = "rankings/_table.html" if request.htmx else "rankings/detail.html"
    return render(request, template, context)
