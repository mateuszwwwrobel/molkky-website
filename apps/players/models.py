from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey
from modelcluster.models import ClusterableModel
from wagtail.admin.panels import FieldPanel, FieldRowPanel, InlinePanel, MultiFieldPanel
from wagtail.fields import RichTextField


def polish_slugify(value):
    """slugify() drops "ł" instead of transliterating it – handle it first."""
    return slugify(str(value).replace("ł", "l").replace("Ł", "L"))


def unique_slug(instance, value, slug_field="slug"):
    """Build a slug from `value` that is unique among instances of the model."""
    base = polish_slugify(value) or "item"
    slug, n = base, 2
    model = type(instance)
    while model.objects.filter(**{slug_field: slug}).exclude(pk=instance.pk).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug


def cms_image(verbose_name):
    """A reference to a Wagtail image. Images live in the CMS database, so no DB constraint is
    created (see apps/core/db.py); a deleted image simply leaves the field pointing nowhere."""
    return models.ForeignKey(
        "wagtailimages.Image",
        verbose_name=verbose_name,
        null=True,
        blank=True,
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name="+",
    )


class Voivodeship(models.TextChoices):
    DOLNOSLASKIE = "dolnoslaskie", "dolnośląskie"
    KUJAWSKO_POMORSKIE = "kujawsko-pomorskie", "kujawsko-pomorskie"
    LUBELSKIE = "lubelskie", "lubelskie"
    LUBUSKIE = "lubuskie", "lubuskie"
    LODZKIE = "lodzkie", "łódzkie"
    MALOPOLSKIE = "malopolskie", "małopolskie"
    MAZOWIECKIE = "mazowieckie", "mazowieckie"
    OPOLSKIE = "opolskie", "opolskie"
    PODKARPACKIE = "podkarpackie", "podkarpackie"
    PODLASKIE = "podlaskie", "podlaskie"
    POMORSKIE = "pomorskie", "pomorskie"
    SLASKIE = "slaskie", "śląskie"
    SWIETOKRZYSKIE = "swietokrzyskie", "świętokrzyskie"
    WARMINSKO_MAZURSKIE = "warminsko-mazurskie", "warmińsko-mazurskie"
    WIELKOPOLSKIE = "wielkopolskie", "wielkopolskie"
    ZACHODNIOPOMORSKIE = "zachodniopomorskie", "zachodniopomorskie"


class Club(models.Model):
    name = models.CharField(_("name"), max_length=200)
    slug = models.SlugField(_("slug"), max_length=200, unique=True, blank=True)
    city = models.CharField(_("city"), max_length=100)
    voivodeship = models.CharField(_("voivodeship"), max_length=30, choices=Voivodeship.choices, blank=True)
    founded_year = models.PositiveSmallIntegerField(_("founded"), null=True, blank=True)
    is_member = models.BooleanField(_("PFM member"), default=True)
    logo = cms_image(_("logo"))
    description = RichTextField(_("description"), blank=True, features=["bold", "italic", "link", "ol", "ul"])
    website = models.URLField(_("website"), blank=True)
    facebook_url = models.URLField("Facebook", blank=True)
    email = models.EmailField(_("e-mail"), blank=True)

    panels = [
        FieldPanel("name"),
        FieldRowPanel([FieldPanel("city"), FieldPanel("voivodeship")]),
        FieldRowPanel([FieldPanel("founded_year"), FieldPanel("is_member")]),
        FieldPanel("logo"),
        FieldPanel("description"),
        MultiFieldPanel([FieldPanel("website"), FieldPanel("facebook_url"), FieldPanel("email")], heading=_("Contact")),
        FieldPanel("slug"),
    ]
    class Meta:
        ordering = ["name"]
        verbose_name = _("club")
        verbose_name_plural = _("clubs")

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("players:club_detail", args=[self.slug])


class Player(ClusterableModel):
    """A competitor in the federation register. Managed by the board in the CMS."""

    first_name = models.CharField(_("first name"), max_length=100)
    last_name = models.CharField(_("last name"), max_length=100)
    slug = models.SlugField(_("slug"), max_length=200, unique=True, blank=True)
    club = models.ForeignKey(
        Club, verbose_name=_("club"), null=True, blank=True, on_delete=models.SET_NULL, related_name="players"
    )
    city = models.CharField(_("city"), max_length=100, blank=True)
    photo = cms_image(_("photo"))
    bio = models.TextField(_("about the player"), blank=True)
    is_national_team = models.BooleanField(_("national team member"), default=False)
    is_public = models.BooleanField(
        _("public profile"), default=True, help_text=_("Hidden profiles are not listed, but results stay visible.")
    )
    created_at = models.DateTimeField(auto_now_add=True)

    panels = [
        FieldRowPanel([FieldPanel("first_name"), FieldPanel("last_name")]),
        FieldRowPanel([FieldPanel("club"), FieldPanel("city")]),
        FieldPanel("is_national_team"),
        FieldPanel("photo"),
        FieldPanel("bio"),
        FieldPanel("is_public"),
        InlinePanel("memberships", heading=_("Federation membership"), label=_("Membership year")),
        FieldPanel("slug"),
    ]

    class Meta:
        ordering = ["last_name", "first_name"]
        verbose_name = _("player")
        verbose_name_plural = _("players")

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def initials(self):
        return f"{self.first_name[:1]}{self.last_name[:1]}".upper()

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.full_name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("players:player_detail", args=[self.slug])

    def is_member(self, year=None):
        """Has the player paid the federation membership for the given year (default: this year)?"""
        return self.memberships.filter(year=year or current_year()).exists()


def current_year():
    return timezone.localdate().year


class MembershipQuerySet(models.QuerySet):
    def for_year(self, year):
        return self.filter(year=year)


class Membership(models.Model):
    """A paid federation membership for one calendar year."""

    player = ParentalKey(Player, verbose_name=_("player"), on_delete=models.CASCADE, related_name="memberships")
    year = models.PositiveSmallIntegerField(_("year"), default=current_year)
    paid_on = models.DateField(_("paid on"), default=timezone.localdate)
    amount = models.DecimalField(_("amount"), max_digits=8, decimal_places=2, null=True, blank=True)
    note = models.CharField(_("note"), max_length=255, blank=True)

    objects = MembershipQuerySet.as_manager()

    panels = [
        FieldPanel("player"),
        FieldRowPanel([FieldPanel("year"), FieldPanel("paid_on"), FieldPanel("amount")]),
        FieldPanel("note"),
    ]

    class Meta:
        ordering = ["-year", "player__last_name", "player__first_name"]
        verbose_name = _("membership")
        verbose_name_plural = _("memberships")
        constraints = [models.UniqueConstraint(fields=["player", "year"], name="one_membership_per_year")]

    def __str__(self):
        return f"{self.player} – {self.year}"


class PlayerStats(models.Model):
    """Match statistics from the Mölkkoteka match databases (filled in by import_history)."""

    player = models.OneToOneField(Player, on_delete=models.CASCADE, related_name="stats")
    singles_won = models.PositiveIntegerField(default=0)
    singles_lost = models.PositiveIntegerField(default=0)
    singles_drawn = models.PositiveIntegerField(default=0)
    sets_won = models.PositiveIntegerField(default=0)
    sets_lost = models.PositiveIntegerField(default=0)
    team_won = models.PositiveIntegerField(default=0)
    team_lost = models.PositiveIntegerField(default=0)
    team_drawn = models.PositiveIntegerField(default=0)
    first_season = models.PositiveSmallIntegerField(null=True, blank=True)
    last_season = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        verbose_name = _("match statistics")
        verbose_name_plural = _("match statistics")

    def __str__(self):
        return str(self.player)

    @property
    def singles_played(self):
        return self.singles_won + self.singles_lost + self.singles_drawn

    @property
    def team_played(self):
        return self.team_won + self.team_lost + self.team_drawn

    @property
    def singles_win_rate(self):
        return round(100 * self.singles_won / self.singles_played) if self.singles_played else None

    @property
    def team_win_rate(self):
        return round(100 * self.team_won / self.team_played) if self.team_played else None
