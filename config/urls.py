from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.contrib import admin
from django.urls import include, path
from django.utils.translation import gettext_lazy as _
from wagtail import urls as wagtail_urls
from wagtail.admin import urls as wagtailadmin_urls
from wagtail.documents import urls as wagtaildocs_urls

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("admin/", include(wagtailadmin_urls)),
    path("documents/", include(wagtaildocs_urls)),
]

# Public site: Polish without prefix (/turnieje/), English under /en/ (/en/tournaments/).
# URL paths are translatable strings – see locale/pl/LC_MESSAGES/django.po.
urlpatterns += i18n_patterns(
    path(_("tournaments/"), include("apps.tournaments.urls")),
    path(_("rankings/"), include("apps.rankings.urls")),
    path(_("account/"), include("allauth.urls")),
    path("", include("apps.players.urls")),
    path("", include(wagtail_urls)),
    prefix_default_language=False,
)

if settings.DEBUG:
    from django.conf.urls.static import static
    from django.contrib.staticfiles.urls import staticfiles_urlpatterns

    urlpatterns = staticfiles_urlpatterns() + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT) + urlpatterns
