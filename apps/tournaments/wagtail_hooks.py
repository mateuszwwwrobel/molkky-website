"""CMS (Wagtail admin) configuration for the federation data: one "Federation" menu
with tournaments, registrations, players, clubs and rankings."""

from django.utils.translation import gettext_lazy as _
from wagtail import hooks
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet, SnippetViewSetGroup

from apps.players.models import Club, Player
from apps.rankings.models import Ranking
from apps.rankings.services import recalculate_all, recalculate_ranking

from .models import Registration, Tournament


class TournamentViewSet(SnippetViewSet):
    model = Tournament
    icon = "date"
    menu_label = _("Tournaments")
    list_display = ["name", "start_date", "city", "category", "format", "is_published"]
    list_filter = ["category", "format", "is_published"]
    list_export = ["name", "start_date", "end_date", "city", "category", "format"]
    ordering = ["-start_date"]


class RegistrationViewSet(SnippetViewSet):
    model = Registration
    icon = "form"
    menu_label = _("Registrations")
    list_display = ["display_name", "tournament", "status", "created_at"]
    list_filter = ["tournament", "status"]
    list_export = ["tournament", "team_name", "display_name", "status", "note", "created_at"]
    copy_view_enabled = False


class PlayerViewSet(SnippetViewSet):
    model = Player
    icon = "user"
    menu_label = _("Players")
    list_display = ["full_name", "club", "city", "license_number", "is_national_team"]
    list_filter = ["club", "is_national_team", "is_public"]
    list_export = ["first_name", "last_name", "club", "city", "license_number"]


class ClubViewSet(SnippetViewSet):
    model = Club
    icon = "group"
    menu_label = _("Clubs")
    list_display = ["name", "city", "voivodeship", "is_member"]
    list_filter = ["voivodeship", "is_member"]


class RankingViewSet(SnippetViewSet):
    model = Ranking
    icon = "list-ol"
    menu_label = _("Rankings")
    list_display = ["name", "season", "mode", "is_active", "updated_at"]


class FederationGroup(SnippetViewSetGroup):
    menu_label = _("Federation")
    menu_icon = "trophy"
    menu_order = 150
    items = [TournamentViewSet, RegistrationViewSet, PlayerViewSet, ClubViewSet, RankingViewSet]


register_snippet(FederationGroup)


# Rankings follow tournament results: recalculate after any change in the CMS.
def _recalculate(request, instance_or_instances):
    instances = instance_or_instances if isinstance(instance_or_instances, list) else [instance_or_instances]
    if any(isinstance(obj, Tournament) for obj in instances):
        recalculate_all()
    for obj in instances:
        if isinstance(obj, Ranking) and obj.pk:
            recalculate_ranking(obj)


hooks.register("after_create_snippet", _recalculate)
hooks.register("after_edit_snippet", _recalculate)
hooks.register("after_delete_snippet", _recalculate)
