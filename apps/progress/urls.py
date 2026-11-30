from django.urls import path

from . import read_views, views

urlpatterns = [
    path("sync/sessions/", views.SessionsPushView.as_view(), name="sync-sessions"),
    path("sync/rewards/", views.RewardsPushView.as_view(), name="sync-rewards"),
    path("sync/assessments/", views.AssessmentsPushView.as_view(), name="sync-assessments"),
    path(
        "children/<uuid:child_id>/sessions/",
        read_views.ChildSessionsView.as_view(),
        name="child-sessions",
    ),
    path(
        "children/<uuid:child_id>/rewards/",
        read_views.ChildRewardsView.as_view(),
        name="child-rewards",
    ),
    path(
        "children/<uuid:child_id>/assessments/",
        read_views.ChildAssessmentsView.as_view(),
        name="child-assessments",
    ),
    path(
        "children/<uuid:child_id>/summary/",
        read_views.ChildSummaryView.as_view(),
        name="child-summary",
    ),
]
