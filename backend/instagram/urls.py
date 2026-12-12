from django.urls import path

from .views import (
    AccountDetailView,
    AccountFetchView,
    AccountListCreateView,
    AccountLookupView,
    ExtractionRunView,
    FetchAllView,
    PostListView,
    PostVideoView,
    SavedDetailView,
    SavedImageView,
    SavedListCreateView,
    StatusView,
    TabAccountDetailView,
    TabDetailView,
    TabListCreateView,
    TabOrderView,
)

urlpatterns = [
    path("status", StatusView.as_view(), name="instagram-status"),
    path("tabs", TabListCreateView.as_view(), name="tab-list"),
    path("tabs/order", TabOrderView.as_view(), name="tab-order"),
    path("tabs/<int:pk>", TabDetailView.as_view(), name="tab-detail"),
    path(
        "tabs/<int:tab_id>/accounts/<int:account_id>",
        TabAccountDetailView.as_view(),
        name="tab-account-detail",
    ),
    path("accounts", AccountListCreateView.as_view(), name="account-list"),
    path("accounts/lookup", AccountLookupView.as_view(), name="account-lookup"),
    path("accounts/<int:pk>", AccountDetailView.as_view(), name="account-detail"),
    path("accounts/<int:pk>/fetch", AccountFetchView.as_view(), name="account-fetch"),
    path("fetch", FetchAllView.as_view(), name="fetch-all"),
    path("extractions/run", ExtractionRunView.as_view(), name="extraction-run"),
    path("posts", PostListView.as_view(), name="post-list"),
    path("posts/<int:pk>/videos/<str:media_id>", PostVideoView.as_view(), name="post-video"),
    path("saved", SavedListCreateView.as_view(), name="saved-list"),
    # id が数値でないときも { detail } の 400 を返すため、文字列で受けて view で検証する。
    path("saved/<str:pk>", SavedDetailView.as_view(), name="saved-detail"),
    path("saved/<str:pk>/images/<str:name>", SavedImageView.as_view(), name="saved-image"),
]
