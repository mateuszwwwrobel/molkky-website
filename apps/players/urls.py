from django.urls import path
from django.utils.translation import gettext_lazy as _

from . import views

app_name = "players"

urlpatterns = [
    path(_("players/"), views.player_list, name="player_list"),
    path(_("players/<slug:slug>/"), views.player_detail, name="player_detail"),
    path(_("clubs/"), views.club_list, name="club_list"),
    path(_("clubs/<slug:slug>/"), views.club_detail, name="club_detail"),
]
