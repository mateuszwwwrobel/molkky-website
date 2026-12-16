from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, FieldRowPanel, InlinePanel, MultiFieldPanel
from wagtail.models import Orderable

from apps.players.models import unique_slug

DEFAULT_POINTS_TABLE = "100, 80, 65, 55, 50, 45, 40, 36, 32, 29, 26, 24, 22, 20, 18, 16"


def parse_points_table(value):
    return [Decimal(part.strip()) for part in value.split(",") if part.strip()]


def validate_points_table(value):
    try:
        parse_points_table(value)
    except Exception as exc:
        raise ValidationError(_("Enter numbers separated by commas, e.g. 100, 80, 65.")) from exc


class Ranking(ClusterableModel):
    class Mode(models.TextChoices):
        AUTOMATIC = "automatic", _("Automatic – calculated from tournament results")
        MANUAL = "manual", _("Manual – entries edited by hand")

    name = models.CharField(_("name"), max_length=200)
    slug = models.SlugField(_("slug"), max_length=200, unique=True, blank=True)
    season = models.PositiveSmallIntegerField(_("season"), null=True, blank=True)
    description = models.TextField(_("description"), blank=True)
    mode = models.CharField(_("mode"), max_length=20, choices=Mode.choices, default=Mode.AUTOMATIC)

    # Provisional rules for automatic mode, until the official PFM rules are defined.
    points_table = models.CharField(
        _("points for places"),
        max_length=500,
        default=DEFAULT_POINTS_TABLE,
        validators=[validate_points_table],
        help_text=_("Points for 1st, 2nd, 3rd… place, separated by commas."),
    )
    participation_points = models.DecimalField(
        _("points for participation"),
        max_digits=6,
        decimal_places=2,
        default=Decimal("10"),
        help_text=_("Points for every place below the table."),
    )
    best_results = models.PositiveSmallIntegerField(
        _("counted results"), null=True, blank=True, help_text=_("Count only the N best results. Empty = all.")
    )

    is_active = models.BooleanField(_("visible on site"), default=True)
    sort_order = models.PositiveSmallIntegerField(_("order"), default=0)
    updated_at = models.DateTimeField(_("last updated"), null=True, blank=True)

    panels = [
        FieldRowPanel([FieldPanel("name"), FieldPanel("season")]),
        FieldPanel("description"),
        FieldPanel("mode"),
        MultiFieldPanel(
            [FieldPanel("points_table"), FieldPanel("participation_points"), FieldPanel("best_results")],
            heading=_("Automatic calculation rules"),
        ),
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

    def points_for_position(self, position):
        table = parse_points_table(self.points_table)
        if 1 <= position <= len(table):
            return table[position - 1]
        return self.participation_points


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
        on_delete=models.SET_NULL,
        related_name="+",
    )

    panels = [FieldRowPanel([FieldPanel("code"), FieldPanel("name"), FieldPanel("tournament")])]

    class Meta(Orderable.Meta):
        verbose_name = _("ranking column")
        verbose_name_plural = _("ranking columns")

    def __str__(self):
        return self.code

    @property
    def title(self):
        return self.name or (str(self.tournament) if self.tournament_id else self.code)


class RankingScore(models.Model):
    """Points a player got in one tournament (column) of a ranking."""

    entry = models.ForeignKey(RankingEntry, on_delete=models.CASCADE, related_name="scores")
    column = models.ForeignKey(RankingColumn, on_delete=models.CASCADE, related_name="scores")
    points = models.DecimalField(_("points"), max_digits=8, decimal_places=2)

    class Meta:
        unique_together = [("entry", "column")]
        verbose_name = _("ranking score")
        verbose_name_plural = _("ranking scores")

    def __str__(self):
        return f"{self.entry.player} – {self.column}: {self.points}"
