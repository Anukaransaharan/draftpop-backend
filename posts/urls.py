from django.urls import path

from . import queue, views


urlpatterns = [
    path("posts/", views.PostsView.as_view()),
    path("posts/<uuid:pk>/", views.DraftView.as_view()),
    path("posts/<uuid:pk>/regenerate/", views.RegenerateView.as_view()),
    path("posts/<uuid:pk>/submit/", views.ReviewView.as_view(), {"action": "submit"}),
    path("posts/<uuid:pk>/approve/", views.ReviewView.as_view(), {"action": "approve"}),
    path("posts/<uuid:pk>/reject/", views.ReviewView.as_view(), {"action": "reject"}),
    path("posts/<uuid:pk>/publish/", views.PublishView.as_view()),
    path("posts/<uuid:pk>/cancel/", views.CancelPublishView.as_view()),
    path("posts/<uuid:pk>/media/", views.MediaUploadView.as_view()),
    path("post-media/<uuid:pk>/", views.MediaView.as_view()),
    path("internal/publishing/", queue.QueueView.as_view()),
    path("internal/publishing/<uuid:pk>/begin/", queue.BeginView.as_view()),
    path("internal/publishing/<uuid:pk>/complete/", queue.CompleteView.as_view()),
]
