from django import template
from django.conf import settings
from django.urls import reverse, translate_url
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from wagtail.models import Locale, Page, Site

register = template.Library()


def _home_page(request):
    site = Site.find_for_request(request)
    if site is None:
        return None
    return site.root_page.localized.specific


@register.simple_tag(takes_context=True)
def main_menu(context):
    """Header navigation: CMS pages marked "show in menus" plus the federation sections."""
    request = context["request"]
    path = request.path
    home = _home_page(request)
    pages = list(home.get_children().live().in_menu().specific()) if home else []

    def item(title, url):
        return {"title": title, "url": url, "active": path.startswith(url)}

    federation = [
        item(_("Tournaments"), reverse("tournaments:list")),
        item(_("Rankings"), reverse("rankings:index")),
        item(_("Clubs"), reverse("players:club_list")),
    ]
    page_items = [item(page.title, page.url) for page in pages]

    # Put the federation sections right after the news page (if there is one), otherwise first.
    news_index = next((i for i, page in enumerate(pages) if page.specific_class.__name__ == "NewsIndexPage"), None)
    insert_at = news_index + 1 if news_index is not None else 0
    return page_items[:insert_at] + federation + page_items[insert_at:]


@register.simple_tag(takes_context=True)
def language_links(context):
    """Links to the current page in every language (translated CMS page or translated URL)."""
    request = context["request"]
    page = context.get("page") if isinstance(context.get("page"), Page) else None
    current = get_language()
    links = []
    for code, name in settings.LANGUAGES:
        url = None
        if page is not None:
            locale = Locale.objects.filter(language_code=code).first()
            translation = page.get_translation_or_none(locale) if locale else None
            if translation and translation.live:
                url = translation.url
            else:
                home = Site.find_for_request(request).root_page
                home_translation = home.get_translation_or_none(locale) if locale else None
                url = (home_translation or home).url
        else:
            url = translate_url(request.get_full_path(), code)
        links.append({"code": code, "name": name, "url": url, "active": code == current})
    return links


@register.simple_tag(takes_context=True)
def home_url(context):
    home = _home_page(context["request"])
    return home.url if home else "/"


@register.filter
def signed(value):
    """Format a ranking movement: +3, −2."""
    if value is None:
        return ""
    return f"+{value}" if value > 0 else f"−{abs(value)}"
