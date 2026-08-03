from django.urls import path

from . import views

urlpatterns = [
    path("sync/sessions/", views.SessionsPushView.as_view(), name="sync-sessions"),
    path("sync/rewards/", views.RewardsPushView.as_view(), name="sync-rewards"),
    path("sync/assessments/", views.AssessmentsPushView.as_view(), name="sync-assessments"),
]
