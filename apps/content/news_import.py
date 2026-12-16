"""News from the old WordPress site (molkky.pl/wp-json): posts become news articles, their images are
copied to Wagtail Images (the old URLs disappear with the old site)."""

import html
import json
import re
import uuid
from datetime import date
from pathlib import PurePosixPath
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, NavigableString, Tag
from django.core.files.images import ImageFile
from django.db import transaction
from django.utils.text import Truncator
from wagtail.images import get_image_model
from wagtail.models import Collection, Locale, Page

from apps.tournaments.history_import import fetch

from .models import NewsIndexPage, NewsPage

SITE = "https://molkky.pl"
POSTS_URL = f"{SITE}/wp-json/wp/v2/posts?per_page=100&_embed=wp:featuredmedia"
COLLECTION = "Aktualności (molkky.pl)"
# Placeholder articles of the new site, replaced by the real news.
DEMO_SLUGS = [
    "podsumowanie-sezonu-2026",
    "kadra-narodowa-na-mistrzostwach-świata",
    "nowe-zasady-rankingu-od-2027-roku",
    "ruszyły-zapisy-na-zimowy-puchar-halowy",
    "szkolenie-sędziów-w-krakowie",
]
# Old addresses → pages of the new site (by slug), or fixed paths.
OLD_PATHS = {
    "polski-ranking-molkky": "/rankingi/",
    "ranking-road-to-masters-2024": "/rankingi/",
    "wyniki": "/turnieje/?when=past",
    "kalendarz": "/turnieje/",
    "aktualnosci": "/aktualnosci/",
}
TEXT_TAGS = {"p", "ul", "ol", "blockquote", "h3", "h4", "h5", "h6"}
CONTAINERS = {"div", "section", "article", "figure", "span", "center", "main", "header", "footer", "aside"}
INLINE = {"a": "a", "b": "b", "strong": "b", "i": "i", "em": "i", "br": "br"}
BLOCK = {"p": "p", "ul": "ul", "ol": "ol", "li": "li", "blockquote": "blockquote", "h3": "h3", "h4": "h4", "h5": "h4", "h6": "h4"}


def clean_url(href):
    """Unwrap Facebook redirects, drop tracking parameters, point molkky.pl pages to the new site."""
    href = html.unescape(href or "").strip()
    parts = urlsplit(href)
    if parts.netloc == "l.facebook.com" and parts.path == "/l.php":
        href = parse_qs(parts.query).get("u", [href])[0]
        parts = urlsplit(href)
    query = [(k, v) for k, v in parse_qs(parts.query).items() if k not in ("fbclid", "__cft__[0]", "__tn__")]
    href = urlunsplit(parts._replace(query=urlencode(query, doseq=True)))
    if parts.netloc in ("molkky.pl", "www.molkky.pl") and "/wp-content/" not in parts.path:
        slug = parts.path.strip("/").split("/")[-1]
        if slug in OLD_PATHS:
            return OLD_PATHS[slug]
        page = Page.objects.filter(slug=slug, locale__language_code="pl").live().first()
        if page:
            return page.url
    return href


class Converter:
    """WordPress HTML → StreamField blocks (text, headings, images, videos)."""

    def __init__(self, image_for):
        self.image_for = image_for  # url, alt → Image or None
        self.blocks = []
        self.text = []

    def convert(self, content):
        soup = BeautifulSoup(content, "html.parser")
        for node in soup.contents:
            self.walk(node)
        self.flush()
        return self.blocks

    def flush(self):
        text = "".join(self.text).strip()
        text = re.sub(r"<(p|h3|h4|b|i)>(\s|&nbsp;|\xa0|<br/>)*</\1>", "", text).strip()
        if re.sub(r"<[^>]+>|&nbsp;|\s", "", text):
            self.blocks.append({"type": "paragraph", "value": text, "id": str(uuid.uuid4())})
        self.text = []

    def add(self, block_type, value):
        self.flush()
        self.blocks.append({"type": block_type, "value": value, "id": str(uuid.uuid4())})

    def walk(self, node):
        if isinstance(node, NavigableString):
            if node.strip():  # loose text inside a <div> (Elementor) – its own paragraph
                self.text.append(f"<p>{html.escape(str(node).strip())}</p>")
            return
        if not isinstance(node, Tag) or node.name in ("script", "style", "noscript"):
            return
        name = node.name
        if name in ("h1", "h2"):
            text = node.get_text(" ", strip=True)
            if text:
                self.add("heading", {"text": text, "anchor": ""})
            return
        if name == "img":
            self.image(node)
            return
        if name == "iframe":
            src = node.get("src", "")
            if "youtube" in src or "vimeo" in src:
                self.add("embed", src.replace("/embed/", "/watch?v=") if "youtube" in src else src)
            return
        if name == "hr":
            self.text.append("<hr/>")
            return
        if name in TEXT_TAGS:
            for img in node.find_all("img"):
                if not self.is_emoji(img):
                    img.extract()
                    self.image(img)
            self.text.append(self.rich(node))
            return
        if name in CONTAINERS or name not in INLINE:
            if self.only_inline(node):
                inner = "".join(self.rich(child) for child in node.contents).strip()
                if re.sub(r"<[^>]+>|\s", "", inner):
                    self.text.append(f"<p>{inner}</p>")
                for img in node.find_all("img"):
                    if not self.is_emoji(img):
                        self.image(img)
                return
            for child in list(node.contents):
                self.walk(child)
            return
        self.text.append(f"<p>{self.rich(node)}</p>")  # inline element at the top level

    @staticmethod
    def is_emoji(img):
        return "emoji" in (img.get("src") or "") or "wp-smiley" in (img.get("class") or [])

    @staticmethod
    def only_inline(node):
        return all(
            isinstance(child, NavigableString) or (isinstance(child, Tag) and child.name in set(INLINE) | {"span", "img"}
                                                   and not child.find(list(TEXT_TAGS | {"div", "h1", "h2"})))
            for child in node.contents
        ) and node.get_text(strip=True) != ""

    def rich(self, node):
        """Rich text HTML of a node with only the tags the editor supports."""
        if isinstance(node, NavigableString):
            return html.escape(str(node), quote=False)
        if not isinstance(node, Tag):
            return ""
        if node.name == "img":
            return html.escape(node.get("alt", "")) if self.is_emoji(node) else ""
        inner = "".join(self.rich(child) for child in node.contents)
        tag = INLINE.get(node.name) or BLOCK.get(node.name)
        if node.name in ("h1", "h2"):
            tag = "h3"
        if tag is None:
            return inner
        if tag == "br":
            return "<br/>"
        if tag == "a":
            href = clean_url(node.get("href"))
            return f'<a href="{html.escape(href)}">{inner}</a>' if href and inner.strip() else inner
        if tag in ("b", "i") and not inner.strip():
            return inner
        return f"<{tag}>{inner}</{tag}>"

    def image(self, img):
        src = largest_src(img)
        image = self.image_for(src, img.get("alt", "")) if src else None
        if image:
            self.add("image", {"image": image.pk, "alt_text": img.get("alt", "") or "", "decorative": False})


def largest_src(img):
    candidates = [(0, img.get("src"))]
    for part in (img.get("srcset") or "").split(","):
        bits = part.strip().split()
        if len(bits) == 2 and bits[1].endswith("w"):
            candidates.append((int(bits[1][:-1]), bits[0]))
    src = max(candidates, key=lambda c: c[0])[1]
    return urljoin(SITE, src) if src else None


class ImageStore:
    """Downloads images once into the "Aktualności (molkky.pl)" collection (found again by file name)."""

    def __init__(self, download=fetch):
        self.download = download
        self.Image = get_image_model()
        root = Collection.get_first_root_node()
        self.collection = Collection.objects.filter(name=COLLECTION).first() or root.add_child(name=COLLECTION)
        self.cache = {}

    def __call__(self, url, alt=""):
        name = PurePosixPath(urlsplit(url).path).name
        stem = re.sub(r"-\d+x\d+$", "", PurePosixPath(name).stem)
        if stem in self.cache:
            return self.cache[stem]
        image = self.Image.objects.filter(collection=self.collection, title=stem).first()
        if image is None:
            try:
                data = self.download(url)
            except Exception:  # noqa: BLE001 – a missing picture shouldn't stop the import
                self.cache[stem] = None
                return None
            from io import BytesIO

            image = self.Image(title=stem, collection=self.collection)
            image.file = ImageFile(BytesIO(data), name=name)
            image.save()
        self.cache[stem] = image
        return image


def featured_url(post):
    """The post's featured picture (the API hides some – then the og:image of the post page); not the logo."""
    if not post.get("featured_media"):
        return None
    media = (post.get("_embedded") or {}).get("wp:featuredmedia") or [{}]
    url = media[0].get("source_url")
    if not url and post.get("link"):
        try:
            page = fetch(post["link"]).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
        found = re.search(r'<meta property="og:image" content="([^"]+)"', page)
        url = found and html.unescape(found.group(1))
    if not url or "logo" in url.lower():
        return None
    return urljoin(SITE, url)


def intro_of(post):
    text = BeautifulSoup(post.get("excerpt", {}).get("rendered", ""), "html.parser").get_text(" ", strip=True)
    text = re.sub(r"\s*\[(…|&hellip;|\.\.\.)\]\s*$", "…", html.unescape(text))
    return Truncator(text).chars(300)


def fetch_posts():
    return json.loads(fetch(POSTS_URL))


@transaction.atomic
def import_news(posts, images=None, remove_demo=False):
    """Create or update the news articles; returns (created, updated, removed demo pages)."""
    images = images or ImageStore()
    locale = Locale.objects.get(language_code="pl")
    index = NewsIndexPage.objects.get(locale=locale)
    removed = 0
    if remove_demo:
        for page in NewsPage.objects.filter(slug__in=DEMO_SLUGS):
            page.delete()
            removed += 1
    created = updated = 0
    for post in sorted(posts, key=lambda p: p["date"]):
        title = html.unescape(BeautifulSoup(post["title"]["rendered"], "html.parser").get_text()).strip()
        body = Converter(images).convert(post["content"]["rendered"])
        cover_url = featured_url(post)
        cover = images(cover_url) if cover_url else None
        if cover is None and body and body[0]["type"] == "image":
            cover = images.Image.objects.get(pk=body[0]["value"]["image"])
        fields = {
            "title": title,
            "date": date.fromisoformat(post["date"][:10]),
            "intro": intro_of(post),
            "image": cover,
            "body": body,
        }
        page = NewsPage.objects.filter(locale=locale, slug=post["slug"]).first()
        if page is None:
            page = index.add_child(instance=NewsPage(slug=post["slug"], locale=locale, **fields))
            created += 1
        else:
            for key, value in fields.items():
                setattr(page, key, value)
            updated += 1
        revision = page.save_revision()
        revision.publish()
        NewsPage.objects.filter(pk=page.pk).update(first_published_at=post.get("date_gmt", post["date"]) + "+00:00")
    return created, updated, removed
