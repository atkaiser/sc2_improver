from django.urls import path

from . import views

urlpatterns = [
    path("", views.library, name="library"),
    path("jobs/<int:job_id>/", views.job_status, name="job-status"),
    path("families/", views.families, name="families"),
    path("families/<str:key>/", views.family_detail, name="family-detail"),
    path("families/<str:key>/correct/", views.correct_family, name="correct-family"),
    path("practice/", views.practice, name="practice"),
    path("review/<int:analysis_id>/", views.review, name="review"),
]
