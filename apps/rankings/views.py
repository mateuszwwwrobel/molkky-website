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
    entries = ranking.entries.select_related("player__club")
    query = request.GET.get("q", "").strip()
    for term in query.split():
        entries = entries.filter(Q(player__first_name__icontains=term) | Q(player__last_name__icontains=term))
    context = {
        "ranking": ranking,
        "rankings": Ranking.objects.filter(is_active=True),
        "entries": entries,
        "q": query,
    }
    template = "rankings/_table.html" if request.htmx else "rankings/detail.html"
    return render(request, template, context)
