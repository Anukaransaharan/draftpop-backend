from django.urls import path

from .views import create_posts, health


urlpatterns = [
    path("health/", health, name="health"),
    path("posts/generate/", create_posts, name="create-posts"),
]
