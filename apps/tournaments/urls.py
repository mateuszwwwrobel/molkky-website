from django.urls import path
from django.utils.translation import gettext_lazy as _

from . import views

app_name = "tournaments"

urlpatterns = [
    path("", views.tournament_list, name="list"),
    path("<slug:slug>/", views.tournament_detail, name="detail"),
    path(_("<slug:slug>/register/"), views.tournament_register, name="register"),
    path(_("registration/<int:pk>/cancel/"), views.registration_cancel, name="registration_cancel"),
]
