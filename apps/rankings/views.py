from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .models import Ranking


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
        # Imported rankings have no history – don't mark everybody as "new".
        "show_movement": ranking.entries.filter(previous_position__isnull=False).exists(),
        "q": query,
    }
    template = "rankings/_table.html" if request.htmx else "rankings/detail.html"
    return render(request, template, context)
