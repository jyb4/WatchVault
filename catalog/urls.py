from django.urls import path
from . import views

urlpatterns = [
    path("", views.ConciergeView.as_view(), name="home"),
    path("discover/", views.HomeView.as_view(), name="discover"),
    path("shows/", views.ShowListView.as_view(), name="show-list"),
    path("guide/", views.semantic_guide, name="semantic-guide"),
    path("api/guide/", views.semantic_guide_api, name="semantic-guide-api"),
    path("api/local-search/", views.local_search, name="local-search"),
    path("api/external-search/", views.external_search, name="external-search"),
    path("shows/source/<int:source_id>/", views.show_from_source, name="source-show"),
    path("shows/<slug:slug>/episodes/", views.episode_page, name="episode-page"),
    path("v2/discover/", views.V2DiscoverView.as_view(), name="v2-discover"),
    path("v2/shows/<slug:slug>/", views.V2ShowDetailView.as_view(), name="v2-show-detail"),
    path("v2/watch-vault/", views.V2WatchlistView.as_view(), name="v2-watchlist"),
    path("v2/recommendations/<slug:slug>/accept/", views.accept_recommendation, name="v2-recommendation-accept"),
    path("shows/<slug:slug>/", views.ShowDetailView.as_view(), name="show-detail"),
    path("my-watchlist/", views.WatchlistView.as_view(), name="watchlist"),
    path("shows/<slug:slug>/watchlist/", views.add_to_watchlist, name="watchlist-add"),
    path("shows/<slug:slug>/watchlist/update/", views.update_watchlist_item, name="watchlist-update"),
    path("shows/<slug:slug>/watchlist/episode/", views.set_episode_progress, name="watchlist-episode-progress"),
    path("shows/<slug:slug>/watchlist/overall-episode/", views.set_overall_episode_progress, name="watchlist-overall-episode-progress"),
    path("shows/<slug:slug>/watchlist/mark-watched/", views.mark_episode_watched, name="watchlist-mark-watched"),
    path("shows/<slug:slug>/watchlist/remove/", views.remove_from_watchlist, name="watchlist-remove"),
    path("shows/import/<int:source_id>/watchlist/", views.import_to_watchlist, name="tvmaze-import-watchlist"),
]
