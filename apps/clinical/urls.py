from django.urls import path

from . import views

urlpatterns = [
    path("assignments/", views.AssignmentListCreateView.as_view(), name="assignment-list"),
    path(
        "assignments/<uuid:pk>/complete/",
        views.AssignmentCompleteView.as_view(),
        name="assignment-complete",
    ),
    path("notes/", views.SessionNoteListCreateView.as_view(), name="note-list"),
    path("notes/<uuid:pk>/", views.SessionNoteDetailView.as_view(), name="note-detail"),
]
