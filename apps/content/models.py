from django.core.paginator import Paginator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey
from wagtail.admin.panels import FieldPanel, FieldRowPanel, InlinePanel, MultiFieldPanel
from wagtail.contrib.forms.models import AbstractEmailForm, AbstractFormField
from wagtail.contrib.forms.panels import FormSubmissionsPanel
from wagtail.contrib.routable_page.models import RoutablePageMixin, path
from wagtail.fields import RichTextField, StreamField
from wagtail.models import Page
from wagtail.search import index

from apps.players.models import Club
from apps.rankings.models import Ranking
from apps.tournaments.models import Tournament

from .blocks import BodyBlock


class HomePage(Page):
    hero_title = models.CharField(_("hero title"), max_length=200)
    hero_text = models.TextField(_("hero text"), blank=True)
    hero_image = models.ForeignKey(
        "wagtailimages.Image",
        verbose_name=_("hero image"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    body = StreamField(BodyBlock(), verbose_name=_("content"), blank=True)

    content_panels = Page.content_panels + [
        MultiFieldPanel([FieldPanel("hero_title"), FieldPanel("hero_text"), FieldPanel("hero_image")], heading="Hero"),
        FieldPanel("body"),
    ]

    max_count_per_parent = 1
    subpage_types = ["content.StandardPage", "content.NewsIndexPage", "content.ContactPage", "content.MolkkotekaPage"]

    class Meta:
        verbose_name = _("home page")

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        context["upcoming_tournaments"] = Tournament.objects.upcoming().select_related("organizer")[:4]
        context["latest_news"] = (
            news_for_locale(self.locale)[:3]
        )
        ranking = Ranking.objects.filter(is_active=True).first()
        context["ranking"] = ranking
        if ranking:
            context["ranking_top"] = ranking.entries.select_related("player__club")[:5]
        context["clubs"] = Club.objects.filter(is_member=True)
        return context


class StandardPage(Page):
    """Generic content page: About, National team, Rules, Mölkkoteka…"""

    intro = models.TextField(_("intro"), blank=True)
    body = StreamField(BodyBlock(), verbose_name=_("content"), blank=True)

    content_panels = Page.content_panels + [FieldPanel("intro"), FieldPanel("body")]
    search_fields = Page.search_fields + [index.SearchField("intro"), index.SearchField("body")]
    subpage_types = ["content.StandardPage", "content.ContactPage"]

    class Meta:
        verbose_name = _("standard page")


class NewsIndexPage(Page):
    intro = models.TextField(_("intro"), blank=True)

    content_panels = Page.content_panels + [FieldPanel("intro")]
    subpage_types = ["content.NewsPage"]
    max_count_per_parent = 1

    class Meta:
        verbose_name = _("news list")

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        news = news_for_locale(self.locale)
        context["news"] = Paginator(news, 9).get_page(request.GET.get("page"))
        return context


def news_for_locale(locale):
    """News in this language; untranslated sites (e.g. English) show the Polish news instead."""
    news = NewsPage.objects.live().order_by("-date", "-first_published_at")
    translated = news.filter(locale=locale)
    return translated if translated.exists() else news.filter(locale__language_code="pl")


class NewsPage(Page):
    date = models.DateField(_("date"), default=timezone.localdate)
    intro = models.TextField(_("intro"), blank=True)
    image = models.ForeignKey(
        "wagtailimages.Image", verbose_name=_("image"), null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    body = StreamField(BodyBlock(), verbose_name=_("content"), blank=True)

    content_panels = Page.content_panels + [
        FieldRowPanel([FieldPanel("date")]),
        FieldPanel("intro"),
        FieldPanel("image"),
        FieldPanel("body"),
    ]
    search_fields = Page.search_fields + [index.SearchField("intro"), index.SearchField("body")]
    parent_page_types = ["content.NewsIndexPage"]
    subpage_types = []

    class Meta:
        verbose_name = _("news article")


class ContactFormField(AbstractFormField):
    page = ParentalKey("ContactPage", on_delete=models.CASCADE, related_name="form_fields")


class ContactPage(AbstractEmailForm):
    """Contact page with a form editors can build themselves; submissions are stored and e-mailed."""

    intro = RichTextField(_("intro"), blank=True)
    thank_you_text = RichTextField(_("thank you text"), blank=True)

    content_panels = AbstractEmailForm.content_panels + [
        FormSubmissionsPanel(),
        FieldPanel("intro"),
        InlinePanel("form_fields", label=_("Form fields")),
        FieldPanel("thank_you_text"),
        MultiFieldPanel(
            [FieldRowPanel([FieldPanel("from_address"), FieldPanel("to_address")]), FieldPanel("subject")],
            heading=_("E-mail"),
        ),
    ]
    subpage_types = []

    class Meta:
        verbose_name = _("contact page")


def _document(label):
    return models.ForeignKey(
        "wagtaildocs.Document", verbose_name=label, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )


class MolkkotekaPage(RoutablePageMixin, Page):
    """The Mölkkoteka: match and ranking statistics app (apps/content/molkkoteka/app.html).

    It reads three Excel files – upload a new version in Documents and choose it here to update it.
    """

    intro = models.TextField(_("intro"), blank=True)
    singles_data = _document(_("singles matches (baza_singlowa.xlsx)"))
    teams_data = _document(_("team matches (baza_druzynowa.xlsx)"))
    ranking_data = _document(_("ranking history (PRM.xlsx)"))

    content_panels = Page.content_panels + [
        FieldPanel("intro"),
        MultiFieldPanel(
            [FieldPanel("singles_data"), FieldPanel("teams_data"), FieldPanel("ranking_data")],
            heading=_("Data files"),
        ),
    ]
    subpage_types = []
    max_count_per_parent = 1

    class Meta:
        verbose_name = _("Mölkkoteka")

    @path("")
    def index(self, request):
        return self.render(request)

    @path("app/")
    def app(self, request):
        from pathlib import Path

        from django.http import HttpResponse
        from django.templatetags.static import static

        source = (Path(__file__).parent / "molkkoteka" / "app.html").read_text(encoding="utf-8")
        for marker, document in (
            ("__SINGLES_URL__", self.singles_data),
            ("__TEAMS_URL__", self.teams_data),
            ("__RANKING_URL__", self.ranking_data),
        ):
            source = source.replace(marker, document.url if document else "")
        source = source.replace("__LOGO_URL__", static("img/pfm-mark.png"))
        response = HttpResponse(source)
        response["X-Frame-Options"] = "SAMEORIGIN"
        return response
