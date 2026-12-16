from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey, ParentalManyToManyField
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, FieldRowPanel, InlinePanel, MultiFieldPanel
from wagtail.fields import RichTextField
from wagtail.models import Orderable

from apps.players.models import cms_image, unique_slug
from apps.rankings.scoring import MULTIPLIERS


class TournamentQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_published=True)

    def upcoming(self):
        return self.published().filter(start_date__gte=timezone.localdate()).order_by("start_date")

    def past(self):
        return self.published().filter(start_date__lt=timezone.localdate()).order_by("-start_date")


class Tournament(ClusterableModel):
    class Category(models.TextChoices):
        CHAMPIONSHIP = "championship", _("Polish Championship")
        RANKING = "ranking", _("Ranking tournament")
        CUP = "cup", _("Cup")
        FRIENDLY = "friendly", _("Friendly")
        INTERNATIONAL = "international", _("International")
        LEAGUE = "league", _("Local league")

    class Format(models.TextChoices):
        SINGLES = "singles", _("Singles")
        DOUBLES = "doubles", _("Doubles")
        TRIPLES = "triples", _("Triples")
        TEAMS = "teams", _("Teams (4+)")

    class EarlyRule(models.TextChoices):
        ALL_MEMBERS = "all", _("Every player in the team is a member")
        ONE_MEMBER = "one", _("At least one player in the team is a member")

    class Phase(models.TextChoices):
        CLOSED = "closed", _("Closed")
        NOT_YET = "not_yet", _("Not open yet")
        MEMBERS = "members", _("Members only")
        OPEN = "open", _("Open to everyone")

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
    short_name = models.CharField(
        _("short name"), max_length=30, blank=True, help_text=_("Column name in the ranking table, e.g. GP1 2026.")
    )
    series = models.CharField(
        _("cycle"),
        max_length=30,
        blank=True,
        help_text=_(
            "For tournaments played every year, e.g. GP1, IMP, DHMP, MM. In the rolling ranking a new "
            "edition replaces the previous one. Empty = a one-off tournament, it counts for a year."
        ),
    )
    ranking_multiplier = models.DecimalField(
        _("ranking multiplier"),
        max_digits=4,
        decimal_places=2,
        choices=MULTIPLIERS,
        default=MULTIPLIERS[1][0],
        help_text=_("Multiplies the points for places, according to the tournament's rank."),
    )
    image = cms_image(_("image"))
    description = RichTextField(_("description"), blank=True)
    entry_fee = models.CharField(_("entry fee"), max_length=100, blank=True)

    registration_open = models.BooleanField(_("online registration open"), default=False)
    members_registration_opens = models.DateTimeField(
        _("registration for members opens"),
        null=True,
        blank=True,
        help_text=_("Early registration for PFM members with a paid membership for the tournament year."),
    )
    registration_opens = models.DateTimeField(
        _("registration for everyone opens"), null=True, blank=True, help_text=_("Empty = right away.")
    )
    early_registration_rule = models.CharField(
        _("early registration rule"), max_length=10, choices=EarlyRule.choices, default=EarlyRule.ALL_MEMBERS
    )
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
        MultiFieldPanel(
            [FieldPanel("rankings"), FieldRowPanel([FieldPanel("short_name"), FieldPanel("series"), FieldPanel("ranking_multiplier")])],
            heading=_("Rankings"),
        ),
        FieldPanel("image"),
        FieldPanel("description"),
        MultiFieldPanel(
            [
                FieldPanel("registration_open"),
                FieldRowPanel([FieldPanel("members_registration_opens"), FieldPanel("registration_opens")]),
                FieldPanel("early_registration_rule"),
                FieldRowPanel([FieldPanel("registration_deadline"), FieldPanel("max_teams")]),
                FieldPanel("entry_fee"),
            ],
            heading=_("Registration"),
        ),
        InlinePanel("results", heading=_("Results"), label=_("Result")),
        FieldRowPanel([FieldPanel("is_published"), FieldPanel("slug")]),
    ]

    class Meta:
        ordering = ["-start_date"]
        verbose_name = _("tournament")
        verbose_name_plural = _("tournaments")

    def __str__(self):
        return f"{self.name} ({self.start_date:%d.%m.%Y})"

    def save(self, *args, **kwargs):
        if not self.slug:
            year = f"{self.start_date:%Y}"
            self.slug = unique_slug(self, self.name if year in self.name else f"{self.name} {year}")
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("tournaments:detail", args=[self.slug])

    def clean(self):
        super().clean()
        if self.members_registration_opens:
            if not self.registration_opens:
                raise ValidationError(
                    {"registration_opens": _("Set when registration opens for everyone, after the members' window.")}
                )
            if self.members_registration_opens >= self.registration_opens:
                raise ValidationError(
                    {"members_registration_opens": _("Members' registration must open before everyone's.")}
                )

    @property
    def membership_year(self):
        """Members need a paid membership for the year the tournament takes place."""
        return self.start_date.year

    def registration_phase(self, now=None):
        now = now or timezone.now()
        if not (self.registration_open and self.is_upcoming):
            return self.Phase.CLOSED
        if self.registration_deadline and now > self.registration_deadline:
            return self.Phase.CLOSED
        if self.registration_opens and now < self.registration_opens:
            if self.members_registration_opens and now >= self.members_registration_opens:
                return self.Phase.MEMBERS
            return self.Phase.NOT_YET
        return self.Phase.OPEN

    @property
    def column_label(self):
        return self.short_name or f"{self.name[:24]} {self.start_date:%Y}"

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
        return max(self.max_teams - self.registrations.filter(status__in=Registration.TAKES_SPOT).count(), 0)

    @property
    def phase(self):
        return self.registration_phase()

    @property
    def accepts_registrations(self):
        return self.phase in (self.Phase.MEMBERS, self.Phase.OPEN)

    @property
    def next_registration_opening(self):
        """When registration opens next (for the "not open yet" notice)."""
        if self.phase != self.Phase.NOT_YET:
            return None
        return self.members_registration_opens or self.registration_opens


class TournamentResult(ClusterableModel):
    """Final placement of a team in a tournament. Entered by editors inline in the tournament form."""

    tournament = ParentalKey(Tournament, on_delete=models.CASCADE, related_name="results")
    position = models.PositiveSmallIntegerField(_("position"))
    position_to = models.PositiveSmallIntegerField(
        _("to position"), null=True, blank=True, help_text=_("For shared places, e.g. 5–8. Empty = one place.")
    )
    team_name = models.CharField(_("team name"), max_length=200, blank=True)
    players = ParentalManyToManyField("players.Player", verbose_name=_("players"), related_name="results")

    panels = [
        FieldRowPanel([FieldPanel("position"), FieldPanel("position_to"), FieldPanel("team_name")]),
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

    @property
    def place_label(self):
        if self.position_to and self.position_to != self.position:
            return f"{self.position}–{self.position_to}"
        return str(self.position)


class Registration(ClusterableModel):
    """A team's entry for a tournament, submitted with the public form on the tournament page."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        CONFIRMED = "confirmed", _("Confirmed")
        WAITLIST = "waitlist", _("Waiting list")
        CANCELLED = "cancelled", _("Cancelled")

    TAKES_SPOT = (Status.PENDING, Status.CONFIRMED)

    tournament = models.ForeignKey(
        Tournament, verbose_name=_("tournament"), on_delete=models.CASCADE, related_name="registrations"
    )
    team_name = models.CharField(_("team name"), max_length=200, blank=True)
    contact_email = models.EmailField(_("contact e-mail"))
    contact_phone = models.CharField(_("contact phone"), max_length=50, blank=True)
    note = models.TextField(_("note for the organizer"), blank=True)
    status = models.CharField(_("status"), max_length=20, choices=Status.choices, default=Status.PENDING)
    is_early = models.BooleanField(
        _("members' early registration"), default=False, help_text=_("Submitted during the members-only window.")
    )
    created_at = models.DateTimeField(_("registered at"), auto_now_add=True)

    panels = [
        FieldPanel("tournament"),
        FieldRowPanel([FieldPanel("team_name"), FieldPanel("status"), FieldPanel("is_early")]),
        InlinePanel("players", heading=_("Players"), label=_("Player"), min_num=1),
        FieldRowPanel([FieldPanel("contact_email"), FieldPanel("contact_phone")], heading=_("Contact")),
        FieldPanel("note"),
    ]

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("registration")
        verbose_name_plural = _("registrations")

    def __str__(self):
        return f"{self.display_name} → {self.tournament.name}"

    @property
    def player_names(self):
        return ", ".join(p.full_name for p in self.players.all())

    @property
    def display_name(self):
        return self.team_name or self.player_names


class RegistrationPlayer(Orderable):
    """A player named in a registration. Linked to the player register when the name matches."""

    registration = ParentalKey(Registration, on_delete=models.CASCADE, related_name="players")
    first_name = models.CharField(_("first name"), max_length=100)
    last_name = models.CharField(_("last name"), max_length=100)
    club_name = models.CharField(_("club"), max_length=200, blank=True)
    player = models.ForeignKey(
        "players.Player",
        verbose_name=_("player in the register"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="registration_entries",
        help_text=_("Filled in automatically when the name matches exactly one player."),
    )

    panels = [
        FieldRowPanel([FieldPanel("first_name"), FieldPanel("last_name")]),
        FieldRowPanel([FieldPanel("club_name"), FieldPanel("player")]),
    ]

    class Meta(Orderable.Meta):
        verbose_name = _("registered player")
        verbose_name_plural = _("registered players")

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"
