from django.db import DatabaseError, connection
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    renderer_classes,
)
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from .serializers import PostBriefSerializer
from .services.post_generation import (
    PostGenerationError,
    PostGenerationUnavailable,
    generate_posts,
)


@api_view(["GET"])
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return Response({"status": "database unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    return Response({"status": "ok"})


@api_view(["POST"])
@authentication_classes([])
@parser_classes([JSONParser])
@renderer_classes([JSONRenderer])
def create_posts(request):
    brief = PostBriefSerializer(data=request.data)
    brief.is_valid(raise_exception=True)

    try:
        posts = generate_posts(brief.validated_data)
    except PostGenerationUnavailable as error:
        return Response({"detail": str(error)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    except PostGenerationError as error:
        return Response({"detail": str(error)}, status=status.HTTP_502_BAD_GATEWAY)

    return Response(posts)
