from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey, ParentalManyToManyField
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, FieldRowPanel, InlinePanel, MultiFieldPanel
from wagtail.fields import RichTextField
from wagtail.search import index

from apps.players.models import unique_slug


class TournamentQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True)

    def upcoming(self):
        return self.published().filter(start_date__gte=timezone.localdate()).order_by("start_date")

    def past(self):
        return self.published().filter(start_date__lt=timezone.localdate()).order_by("-start_date")


class Tournament(index.Indexed, ClusterableModel):
    class Category(models.TextChoices):
        CHAMPIONSHIP = "championship", _("Polish Championship")
        RANKING = "ranking", _("Ranking tournament")
        CUP = "cup", _("Cup")
        FRIENDLY = "friendly", _("Friendly")
        INTERNATIONAL = "international", _("International")

    class Format(models.TextChoices):
        SINGLES = "singles", _("Singles")
        DOUBLES = "doubles", _("Doubles")
        TRIPLES = "triples", _("Triples")
        TEAMS = "teams", _("Teams (4+)")

    TEAM_SIZES = {Format.SINGLES: 1, Format.DOUBLES: 2, Format.TRIPLES: 3, Format.TEAMS: 6}

    name = models.CharField(_("name"), max_length=200)
    slug = models.SlugField(_("slug"), max_length=200, unique=True, blank=True)
    start_date = models.DateField(_("start date"))
    end_date = models.DateField(_("end date"), null=True, blank=True)
    city = models.CharField(_("city"), max_length=100)
    venue = models.CharField(_("venue"), max_length=200, blank=True)
    address = models.CharField(_("address"), max_length=255, blank=True)
    organizer = models.ForeignKey(
        "players.Club",
        verbose_name=_("organizer"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="organized_tournaments",
    )
    category = models.CharField(_("category"), max_length=20, choices=Category.choices, default=Category.RANKING)
    format = models.CharField(_("format"), max_length=20, choices=Format.choices, default=Format.DOUBLES)
    rankings = ParentalManyToManyField(
        "rankings.Ranking", verbose_name=_("counts towards rankings"), blank=True, related_name="tournaments"
    )
    image = models.ForeignKey(
        "wagtailimages.Image", verbose_name=_("image"), null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    description = RichTextField(_("description"), blank=True)
    entry_fee = models.CharField(_("entry fee"), max_length=100, blank=True)

    registration_open = models.BooleanField(_("online registration open"), default=False)
    registration_deadline = models.DateTimeField(_("registration deadline"), null=True, blank=True)
    max_teams = models.PositiveIntegerField(_("team limit"), null=True, blank=True)

    is_published = models.BooleanField(_("published"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TournamentQuerySet.as_manager()

    panels = [
        FieldPanel("name"),
        FieldRowPanel([FieldPanel("start_date"), FieldPanel("end_date")]),
        FieldRowPanel([FieldPanel("category"), FieldPanel("format")]),
        MultiFieldPanel(
            [FieldPanel("city"), FieldPanel("venue"), FieldPanel("address"), FieldPanel("organizer")],
            heading=_("Place"),
        ),
        FieldPanel("rankings"),
        FieldPanel("image"),
        FieldPanel("description"),
        MultiFieldPanel(
            [
                FieldPanel("registration_open"),
                FieldRowPanel([FieldPanel("registration_deadline"), FieldPanel("max_teams")]),
                FieldPanel("entry_fee"),
            ],
            heading=_("Registration"),
        ),
        InlinePanel("results", heading=_("Results"), label=_("Result")),
        FieldRowPanel([FieldPanel("is_published"), FieldPanel("slug")]),
    ]
    search_fields = [index.SearchField("name"), index.SearchField("city"), index.AutocompleteField("name")]

    class Meta:
        ordering = ["-start_date"]
        verbose_name = _("tournament")
        verbose_name_plural = _("tournaments")

    def __str__(self):
        return f"{self.name} ({self.start_date:%d.%m.%Y})"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, f"{self.name} {self.start_date:%Y}")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("tournaments:detail", args=[self.slug])

    @property
    def team_size(self):
        return self.TEAM_SIZES[self.format]

    @property
    def is_upcoming(self):
        return self.start_date >= timezone.localdate()

    @property
    def is_finished(self):
        return (self.end_date or self.start_date) < timezone.localdate()

    def active_registrations(self):
        return self.registrations.exclude(status=Registration.Status.CANCELLED)

    @property
    def spots_left(self):
        if self.max_teams is None:
            return None
        return max(self.max_teams - self.active_registrations().count(), 0)

    @property
    def accepts_registrations(self):
        if not (self.registration_open and self.is_upcoming):
            return False
        if self.registration_deadline and timezone.now() > self.registration_deadline:
            return False
        return True


class TournamentResult(ClusterableModel):
    """Final placement of a team in a tournament. Entered by editors inline in the tournament form."""

    tournament = ParentalKey(Tournament, on_delete=models.CASCADE, related_name="results")
    position = models.PositiveSmallIntegerField(_("position"))
    team_name = models.CharField(_("team name"), max_length=200, blank=True)
    players = ParentalManyToManyField("players.Player", verbose_name=_("players"), related_name="results")

    panels = [
        FieldRowPanel([FieldPanel("position"), FieldPanel("team_name")]),
        FieldPanel("players"),
    ]

    class Meta:
        ordering = ["position"]
        verbose_name = _("result")
        verbose_name_plural = _("results")

    def __str__(self):
        return f"{self.position}. {self.display_name}"

    @property
    def display_name(self):
        return self.team_name or ", ".join(p.full_name for p in self.players.all())


class Registration(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        CONFIRMED = "confirmed", _("Confirmed")
        WAITLIST = "waitlist", _("Waiting list")
        CANCELLED = "cancelled", _("Cancelled")

    tournament = models.ForeignKey(
        Tournament, verbose_name=_("tournament"), on_delete=models.CASCADE, related_name="registrations"
    )
    team_name = models.CharField(_("team name"), max_length=200, blank=True)
    players = models.ManyToManyField("players.Player", verbose_name=_("players"), related_name="registrations")
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("registered by"),
        null=True,
        on_delete=models.SET_NULL,
        related_name="tournament_registrations",
    )
    status = models.CharField(_("status"), max_length=20, choices=Status.choices, default=Status.PENDING)
    note = models.TextField(_("note for the organizer"), blank=True)
    created_at = models.DateTimeField(_("registered at"), auto_now_add=True)

    panels = [
        FieldPanel("tournament"),
        FieldRowPanel([FieldPanel("team_name"), FieldPanel("status")]),
        FieldPanel("players"),
        FieldPanel("note"),
    ]

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("registration")
        verbose_name_plural = _("registrations")

    def __str__(self):
        return f"{self.display_name} → {self.tournament.name}"

    @property
    def display_name(self):
        return self.team_name or ", ".join(p.full_name for p in self.players.all())
