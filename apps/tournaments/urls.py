from django.urls import path
from django.utils.translation import gettext_lazy as _

from . import views

app_name = "tournaments"

urlpatterns = [
    path("", views.tournament_list, name="list"),
    path(_("medals/"), views.medals, name="medals"),
    path("grand-prix/", views.grand_prix, name="grand_prix"),
    path("grand-prix/<int:year>/", views.grand_prix, name="grand_prix_season"),
    path("<slug:slug>/", views.tournament_detail, name="detail"),
    path(_("<slug:slug>/register/"), views.tournament_register, name="register"),
]
