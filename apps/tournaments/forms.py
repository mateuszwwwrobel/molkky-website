import time

from django import forms
from django.core import signing
from django.utils.translation import gettext_lazy as _

from .models import Tournament
from .services import PlayerEntry, team_size_limits, team_size_message

MIN_FILL_SECONDS = 3  # bots submit instantly
FORM_SALT = "tournament-registration"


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
    """Public team registration – no account needed."""

    team_name = forms.CharField(label=_("Team name"), max_length=200, required=False)
    contact_email = forms.EmailField(
        label=_("Contact e-mail"), help_text=_("We will send the confirmation here.")
    )
    contact_phone = forms.CharField(label=_("Phone"), max_length=50, required=False)
    note = forms.CharField(
        label=_("Note for the organizer"), widget=forms.Textarea(attrs={"rows": 2}), required=False
    )
    consent = forms.BooleanField(
        label=_(
            "I agree to the processing of the entered data by the Polish Mölkky Federation to organise "
            "the tournament. Player names will be published on the tournament page."
        )
    )
    # Spam protection: a field people never see and a signed render time.
    website = forms.CharField(required=False, widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}))
    started = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, tournament, **kwargs):
        super().__init__(*args, **kwargs)
        self.tournament = tournament
        self.min_players, self.max_players = team_size_limits(tournament)
        self.members_only = tournament.phase == Tournament.Phase.MEMBERS
        self.fields["started"].initial = signing.dumps(time.time(), salt=FORM_SALT)
        if self.max_players == 1:
            del self.fields["team_name"]
        for i in range(self.max_players):
            required = i < self.min_players
            self.fields[f"player_{i}_first_name"] = forms.CharField(label=_("First name"), max_length=100, required=False)
            self.fields[f"player_{i}_last_name"] = forms.CharField(label=_("Last name"), max_length=100, required=False)
            self.fields[f"player_{i}_club"] = forms.CharField(label=_("Club"), max_length=200, required=False)
            if required:
                self.fields[f"player_{i}_first_name"].widget.attrs["required"] = True
                self.fields[f"player_{i}_last_name"].widget.attrs["required"] = True

    def player_rows(self):
        """Bound fields grouped per player, for the template."""
        return [
            {
                "number": i + 1,
                "required": i < self.min_players,
                "first_name": self[f"player_{i}_first_name"],
                "last_name": self[f"player_{i}_last_name"],
                "club": self[f"player_{i}_club"],
            }
            for i in range(self.max_players)
        ]

    def clean_website(self):
        if self.cleaned_data["website"]:
            raise forms.ValidationError(_("Something went wrong. Please try again."))
        return ""

    def clean_started(self):
        try:
            started = signing.loads(self.cleaned_data["started"], salt=FORM_SALT, max_age=60 * 60 * 6)
        except signing.BadSignature as exc:
            raise forms.ValidationError(_("The form has expired. Please refresh the page.")) from exc
        if time.time() - started < MIN_FILL_SECONDS:
            raise forms.ValidationError(_("Something went wrong. Please try again."))
        return started

    def clean(self):
        cleaned = super().clean()
        players = []
        for i in range(self.max_players):
            first = cleaned.get(f"player_{i}_first_name", "").strip()
            last = cleaned.get(f"player_{i}_last_name", "").strip()
            if first and last:
                players.append(PlayerEntry(first, last, cleaned.get(f"player_{i}_club", "")))
            elif first or last:
                self.add_error(f"player_{i}_last_name" if first else f"player_{i}_first_name", _("Enter the full name."))
        if not self.min_players <= len(players) <= self.max_players:
            raise forms.ValidationError(team_size_message(self.tournament))
        cleaned["players"] = players
        return cleaned
