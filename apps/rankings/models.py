from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, FieldRowPanel, InlinePanel
from wagtail.models import Orderable

from apps.players.models import unique_slug

from .scoring import FORMATS, MULTIPLIERS, places_for_points


def validate_points_table(value):
    """Kept for migration 0001 (the provisional points table was replaced by the PFM rules)."""


class Ranking(ClusterableModel):
    class Mode(models.TextChoices):
        AUTOMATIC = "automatic", _("Automatic – PFM rules, from tournament results and imported columns")
        MANUAL = "manual", _("Manual – entries edited by hand, never recalculated")

    name = models.CharField(_("name"), max_length=200)
    slug = models.SlugField(_("slug"), max_length=200, unique=True, blank=True)
    season = models.PositiveSmallIntegerField(_("season"), null=True, blank=True)
    description = models.TextField(_("description"), blank=True)
    mode = models.CharField(_("mode"), max_length=20, choices=Mode.choices, default=Mode.AUTOMATIC)
    is_rolling = models.BooleanField(
        _("rolling ranking"),
        default=False,
        help_text=_(
            "Old tournaments drop out: a cyclic tournament when its next edition is played, "
            "others a year after they were played (like the PRM). Off = a season ranking, all columns count."
        ),
    )

    is_active = models.BooleanField(_("visible on site"), default=True)
    sort_order = models.PositiveSmallIntegerField(_("order"), default=0)
    updated_at = models.DateTimeField(_("last updated"), null=True, blank=True)

    panels = [
        FieldRowPanel([FieldPanel("name"), FieldPanel("season")]),
        FieldPanel("description"),
        FieldRowPanel([FieldPanel("mode"), FieldPanel("is_rolling")]),
        InlinePanel(
            "columns",
            heading=_("Tournament columns"),
            label=_("Column"),
            help_text=_("Tournaments shown as columns in the ranking table, with the points from each."),
        ),
        FieldRowPanel([FieldPanel("is_active"), FieldPanel("sort_order"), FieldPanel("slug")]),
    ]

    class Meta:
        ordering = ["sort_order", "-season", "name"]
        verbose_name = _("ranking")
        verbose_name_plural = _("rankings")

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("rankings:detail", args=[self.slug])


class RankingEntry(models.Model):
    ranking = ParentalKey(Ranking, on_delete=models.CASCADE, related_name="entries")
    player = models.ForeignKey(
        "players.Player", verbose_name=_("player"), on_delete=models.CASCADE, related_name="ranking_entries"
    )
    position = models.PositiveIntegerField(_("position"))
    previous_position = models.PositiveIntegerField(_("previous position"), null=True, blank=True)
    points = models.DecimalField(_("points"), max_digits=8, decimal_places=2, default=0)
    tournaments_played = models.PositiveIntegerField(_("tournaments"), default=0)

    panels = [
        FieldPanel("ranking"),
        FieldRowPanel([FieldPanel("position"), FieldPanel("player")]),
        FieldRowPanel([FieldPanel("points"), FieldPanel("tournaments_played")]),
    ]

    class Meta:
        ordering = ["position", "id"]
        unique_together = [("ranking", "player")]
        verbose_name = _("ranking entry")
        verbose_name_plural = _("ranking entries")

    def __str__(self):
        return f"{self.position}. {self.player}"

    @property
    def movement(self):
        """Positive = moved up, negative = moved down, None = new entry."""
        if self.previous_position is None:
            return None
        return self.previous_position - self.position


class RankingColumn(Orderable):
    """A tournament shown as a column of the ranking table (e.g. "GP1 2026")."""

    ranking = ParentalKey(Ranking, on_delete=models.CASCADE, related_name="columns")
    code = models.CharField(_("short name"), max_length=30, help_text=_("E.g. GP1 2026."))
    name = models.CharField(_("full name"), max_length=200, blank=True)
    tournament = models.ForeignKey(
        "tournaments.Tournament",
        verbose_name=_("tournament"),
        null=True,
        blank=True,
        on_delete=models.CASCADE,  # a deleted tournament takes its column and points with it
        related_name="+",
        help_text=_("Empty = imported points, kept as they are."),
    )
    # For imported columns: when the tournament was played and its cycle (for the rolling ranking).
    played_on = models.DateField(_("played on"), null=True, blank=True)
    series = models.CharField(_("cycle"), max_length=30, blank=True, help_text=_("E.g. GP1 – see the tournament form."))
    is_counted = models.BooleanField(
        _("counts"), default=True, editable=False, help_text=_("False = dropped out of the rolling ranking.")
    )
    # For imported columns: the rules the points were given by (lets us show places on player pages).
    format = models.CharField(_("format"), max_length=20, choices=FORMATS, blank=True)
    multiplier = models.DecimalField(
        _("ranking multiplier"), max_digits=4, decimal_places=2, choices=MULTIPLIERS, null=True, blank=True
    )

    panels = [
        FieldRowPanel([FieldPanel("code"), FieldPanel("name"), FieldPanel("tournament")]),
        FieldRowPanel([FieldPanel("format"), FieldPanel("multiplier"), FieldPanel("played_on"), FieldPanel("series")]),
    ]

    class Meta(Orderable.Meta):
        verbose_name = _("ranking column")
        verbose_name_plural = _("ranking columns")

    def __str__(self):
        return self.code

    @property
    def title(self):
        return self.name or (str(self.tournament) if self.tournament_id else self.code)

    @property
    def edition_date(self):
        if self.tournament_id:
            return self.tournament.end_date or self.tournament.start_date
        return self.played_on

    @property
    def edition_series(self):
        return self.tournament.series if self.tournament_id else self.series

    def places_for(self, points):
        """(first, last) place that gives these points, or None when the rules are unknown."""
        tournament_format = self.tournament.format if self.tournament_id else self.format
        multiplier = self.tournament.ranking_multiplier if self.tournament_id else self.multiplier
        if not tournament_format or multiplier is None:
            return None
        return places_for_points(tournament_format, multiplier, points)


class RankingScore(models.Model):
    """Points a player got in one tournament (column) of a ranking.

    Kept with the player, not the ranking entry: a tournament that dropped out of a rolling
    ranking keeps its points for the player's history.
    """

    player = models.ForeignKey(
        "players.Player", verbose_name=_("player"), on_delete=models.CASCADE, related_name="ranking_scores"
    )
    column = models.ForeignKey(RankingColumn, on_delete=models.CASCADE, related_name="scores")
    points = models.DecimalField(_("points"), max_digits=8, decimal_places=2)

    class Meta:
        unique_together = [("player", "column")]
        verbose_name = _("ranking score")
        verbose_name_plural = _("ranking scores")

    def __str__(self):
        return f"{self.player} – {self.column}: {self.points}"
