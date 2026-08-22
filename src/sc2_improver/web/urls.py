from django.urls import path

from . import views

urlpatterns = [
    path("", views.library, name="library"),
    path("jobs/<int:job_id>/", views.job_status, name="job-status"),
    path("families/", views.families, name="families"),
    path("families/<str:key>/", views.family_detail, name="family-detail"),
    path(
        "families/<str:key>/replays/<str:content_sha256>/download/",
        views.download_family_replay,
        name="download-family-replay",
    ),
    path("families/<str:key>/correct/", views.correct_family, name="correct-family"),
    path("practice/", views.practice, name="practice"),
    path("practice/watch/start/", views.start_replay_watch, name="start-replay-watch"),
    path("practice/watch/stop/", views.stop_replay_watch, name="stop-replay-watch"),
    path("practice/watch/status/", views.replay_watch_status, name="replay-watch-status"),
    path("review/<int:analysis_id>/", views.review, name="review"),
]
