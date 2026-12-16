"""CMS screen: upload tournament results from an Excel file (upload → preview → confirm)."""

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.rankings.services import recalculate_all

from .models import Tournament
from .results_import import (
    ResultsFileError,
    preview,
    read_results,
    rows_from_session,
    rows_to_session,
    save_results,
    template_workbook,
)

SESSION_KEY = "results_import"
PERMISSION = "tournaments.change_tournament"


class ResultsUploadForm(forms.Form):
    tournament = forms.ModelChoiceField(
        label=gettext_lazy("Tournament"), queryset=Tournament.objects.order_by("-start_date")
    )
    file = forms.FileField(
        label=gettext_lazy("Excel file (.xlsx)"),
        widget=forms.ClearableFileInput(attrs={"accept": ".xlsx"}),
    )


def _check(request):
    if not request.user.has_perm(PERMISSION):
        raise PermissionDenied


def results_import(request):
    _check(request)
    context = {"page_title": _("Import results"), "header_icon": "upload"}

    if request.method == "POST" and request.POST.get("step") == "confirm":
        data = request.session.get(SESSION_KEY)
        if not data:
            messages.error(request, _("The upload has expired – choose the file again."))
            return redirect("results_import:import")
        tournament = get_object_or_404(Tournament, pk=data["tournament"])
        rows = rows_from_session(data["rows"])
        created = save_results(tournament, rows)
        del request.session[SESSION_KEY]
        recalculate_all()
        messages.success(
            request,
            _("Results of “%(tournament)s” saved: %(rows)s places, %(new)s new players. Rankings recalculated.")
            % {"tournament": tournament.name, "rows": len(rows), "new": created},
        )
        return redirect(reverse("wagtailsnippets_tournaments_tournament:edit", args=[tournament.pk]))

    if request.method == "POST":
        form = ResultsUploadForm(request.POST, request.FILES)
        if form.is_valid():
            tournament = form.cleaned_data["tournament"]
            try:
                rows = read_results(form.cleaned_data["file"])
            except ResultsFileError as exc:
                form.add_error("file", str(exc))
            else:
                request.session[SESSION_KEY] = {"tournament": tournament.pk, "rows": rows_to_session(rows)}
                preview_rows, warnings = preview(tournament, rows)
                context.update(
                    tournament=tournament,
                    preview_rows=preview_rows,
                    warnings=warnings,
                    new_players=sum(1 for r in preview_rows for p in r.players if p.status == "new"),
                    existing_results=tournament.results.count(),
                    rankings=list(tournament.rankings.all()),
                )
                return TemplateResponse(request, "tournaments/admin/results_preview.html", context)
    else:
        form = ResultsUploadForm(initial={"tournament": request.GET.get("tournament")})

    context["form"] = form
    return TemplateResponse(request, "tournaments/admin/results_upload.html", context)


def results_template(request):
    _check(request)
    tournament = Tournament.objects.filter(pk=request.GET.get("tournament") or None).first()
    response = HttpResponse(
        template_workbook(tournament),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    filename = f"wyniki-{tournament.slug}.xlsx" if tournament else "wyniki-wzor.xlsx"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
