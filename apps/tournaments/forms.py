from django import forms
from django.utils.translation import gettext_lazy as _

from apps.players.models import Player

from .models import Tournament


class TournamentFilterForm(forms.Form):
    WHEN_CHOICES = [("upcoming", _("Upcoming")), ("past", _("Archive"))]

    q = forms.CharField(label=_("Search"), required=False)
    when = forms.ChoiceField(label=_("When"), choices=WHEN_CHOICES, required=False)
    category = forms.ChoiceField(
        label=_("Category"), choices=[("", _("All categories")), *Tournament.Category.choices], required=False
    )
    year = forms.TypedChoiceField(label=_("Year"), coerce=int, required=False, empty_value=None)

    def __init__(self, *args, years=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["year"].choices = [("", _("All years")), *[(y, y) for y in years]]


class RegistrationForm(forms.Form):
    team_name = forms.CharField(label=_("Team name"), max_length=200, required=False)
    partners = forms.ModelMultipleChoiceField(
        label=_("Teammates"),
        queryset=Player.objects.all(),
        required=False,
        widget=forms.MultipleHiddenInput,
    )
    note = forms.CharField(label=_("Note for the organizer"), widget=forms.Textarea(attrs={"rows": 3}), required=False)

    def __init__(self, *args, tournament, captain, **kwargs):
        super().__init__(*args, **kwargs)
        self.tournament = tournament
        self.fields["partners"].queryset = Player.objects.exclude(pk=captain.pk)
        if tournament.format == Tournament.Format.SINGLES:
            del self.fields["partners"]
            del self.fields["team_name"]
