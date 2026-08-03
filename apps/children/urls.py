from django.urls import path

from . import views

urlpatterns = [
    path("sync/children/", views.ChildrenPushView.as_view(), name="sync-children"),
    path("children/<uuid:pk>/", views.ChildDeleteView.as_view(), name="child-detail"),
    path(
        "children/<uuid:child_id>/invites/",
        views.ChildInviteCreateView.as_view(),
        name="child-invite-create",
    ),
    path("invites/redeem/", views.InviteRedeemView.as_view(), name="invite-redeem"),
    path(
        "children/<uuid:child_id>/access/",
        views.ChildAccessListView.as_view(),
        name="child-access-list",
    ),
    path(
        "children/<uuid:child_id>/access/<uuid:grant_id>/",
        views.ChildAccessRevokeView.as_view(),
        name="child-access-revoke",
    ),
    path("caseload/", views.CaseloadView.as_view(), name="caseload"),
]
