"""CMS (Wagtail admin) configuration for the federation data: one "Federation" menu
with tournaments, registrations, players, clubs and rankings."""

from django.utils.translation import gettext_lazy as _
from wagtail import hooks
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet, SnippetViewSetGroup

from apps.players.models import Club, Membership, Player
from apps.rankings.models import Ranking, RankingEntry
from apps.rankings.services import recalculate_all, recalculate_ranking

from .models import Registration, Tournament


class FederationViewSet(SnippetViewSet):
    # Federation data lives in its own database – search with plain ORM queries
    # instead of Wagtail's search index (which is stored in the CMS database).
    search_backend_name = None


class TournamentViewSet(FederationViewSet):
    model = Tournament
    search_fields = ["name", "city"]
    icon = "date"
    menu_label = _("Tournaments")
    list_display = ["name", "start_date", "city", "category", "format", "is_published"]
    list_filter = ["category", "format", "is_published"]
    list_export = ["name", "start_date", "end_date", "city", "category", "format"]
    ordering = ["-start_date"]


class RegistrationViewSet(FederationViewSet):
    model = Registration
    icon = "form"
    menu_label = _("Registrations")
    search_fields = ["team_name", "players__first_name", "players__last_name", "contact_email"]
    list_display = ["display_name", "tournament", "status", "is_early", "created_at"]
    list_filter = ["tournament", "status", "is_early"]
    list_export = [
        "tournament", "team_name", "player_names", "status", "contact_email", "contact_phone", "note", "created_at"
    ]
    copy_view_enabled = False


class PlayerViewSet(FederationViewSet):
    model = Player
    search_fields = ["first_name", "last_name"]
    icon = "user"
    menu_label = _("Players")
    list_display = ["full_name", "club", "city", "is_national_team"]
    list_filter = ["club", "is_national_team", "is_public"]
    list_export = ["first_name", "last_name", "club", "city"]


class MembershipViewSet(FederationViewSet):
    model = Membership
    icon = "tick-inverse"
    menu_label = _("Memberships")
    search_fields = ["player__first_name", "player__last_name"]
    list_display = ["player", "year", "paid_on", "amount"]
    list_filter = ["year"]
    list_export = ["player", "year", "paid_on", "amount", "note"]
    ordering = ["-year", "player__last_name"]


class ClubViewSet(FederationViewSet):
    model = Club
    search_fields = ["name", "city"]
    icon = "group"
    menu_label = _("Clubs")
    list_display = ["name", "city", "voivodeship", "is_member"]
    list_filter = ["voivodeship", "is_member"]


class RankingViewSet(FederationViewSet):
    model = Ranking
    search_fields = ["name"]
    icon = "list-ol"
    menu_label = _("Rankings")
    list_display = ["name", "season", "mode", "is_active", "updated_at"]


class RankingEntryViewSet(FederationViewSet):
    model = RankingEntry
    icon = "list-ul"
    menu_label = _("Ranking entries")
    search_fields = ["player__first_name", "player__last_name"]
    list_display = ["position", "player", "points", "tournaments_played", "ranking"]
    list_filter = ["ranking"]
    list_export = ["ranking", "position", "player", "points", "tournaments_played"]
    ordering = ["ranking", "position"]
    list_per_page = 100


class FederationGroup(SnippetViewSetGroup):
    menu_label = _("Federation")
    menu_icon = "trophy"
    menu_order = 150
    items = [
        TournamentViewSet,
        RegistrationViewSet,
        PlayerViewSet,
        MembershipViewSet,
        ClubViewSet,
        RankingViewSet,
        RankingEntryViewSet,
    ]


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
