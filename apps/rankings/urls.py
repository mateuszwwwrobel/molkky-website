from django.urls import path

from . import views

app_name = "rankings"

urlpatterns = [
    path("", views.ranking_index, name="index"),
    path("<slug:slug>/", views.ranking_detail, name="detail"),
]
