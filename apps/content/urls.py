from django.urls import path

from . import views

urlpatterns = [
    path("packs/current/", views.CurrentContentPackView.as_view(), name="content-pack-current"),
    path("exercises/", views.ExerciseListView.as_view(), name="content-exercises"),
]
