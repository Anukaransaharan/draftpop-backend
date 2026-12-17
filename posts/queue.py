import base64
from datetime import timedelta
from secrets import compare_digest

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from . import workflow
from .models import Post, Publication


MAX_ATTEMPTS = 3


class AttemptInput(serializers.Serializer):
    execution_id = serializers.UUIDField()


class ResultInput(AttemptInput):
    success = serializers.BooleanField()
    provider_id = serializers.CharField(max_length=160, required=False, allow_blank=True)
    detail = serializers.CharField(max_length=300, required=False, allow_blank=True)


class WorkerView(APIView):
    authentication_classes = []

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        token = settings.PUBLISH_WORKER_TOKEN
        authorization = request.headers.get("Authorization", "")
        if not token or not compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            raise PermissionDenied("Worker credentials are required.")


def locked_publication(pk):
    reference = get_object_or_404(Publication.objects.only("post_id"), pk=pk)
    post = Post.objects.select_for_update().get(pk=reference.post_id)
    publication = Publication.objects.select_for_update().get(pk=pk)
    return post, publication


class QueueView(WorkerView):
    def get(self, request):
        window = timezone.now() + timedelta(days=1)
        jobs = Publication.objects.filter(state__in=workflow.ACTIVE, available_at__lte=window)
        jobs = jobs.order_by("available_at", "pk").values("id", "available_at")[:250]
        return Response(list(jobs))


class BeginView(WorkerView):
    @transaction.atomic
    def post(self, request, pk):
        data = AttemptInput(data=request.data)
        data.is_valid(raise_exception=True)
        post, publication = locked_publication(pk)
        if publication.state not in workflow.ACTIVE:
            return Response({"action": "skip"})
        if publication.revision != post.revision or post.approved_revision != post.revision:
            publication.state = Publication.State.CANCELED
            publication.save(update_fields=["state"])
            workflow.log(publication, "canceled", "Approval no longer applies to this revision.")
            return Response({"action": "skip"})

        now = timezone.now()
        next_time = publication.lease_until if publication.state == Publication.State.RUNNING else publication.available_at
        if next_time and next_time > now:
            return Response({"action": "delay", "until": next_time})

        if publication.attempts >= MAX_ATTEMPTS:
            publication.state = Publication.State.FAILED
            publication.save(update_fields=["state"])
            workflow.log(publication, "failed", "The worker stopped before confirming the final attempt.")
            workflow.sync_publication_status(post)
            return Response({"action": "skip"})

        publication.state = Publication.State.RUNNING
        publication.execution_id = data.validated_data["execution_id"]
        publication.lease_until = now + timedelta(seconds=45)
        publication.attempts += 1
        publication.save(update_fields=["state", "execution_id", "lease_until", "attempts"])
        workflow.log(publication, "started", "Mock publishing attempt started.")
        image = publication.media if publication.media_id else None
        return Response({
            "action": "publish",
            "publication": str(publication.id),
            "platform": publication.platform,
            "simulation": publication.simulation,
            "attempt": publication.attempts,
            "post": publication.snapshot,
            "media": {"type": image.content_type, "content": base64.b64encode(image.data).decode()} if image else None,
        })


class CompleteView(WorkerView):
    @transaction.atomic
    def post(self, request, pk):
        result = ResultInput(data=request.data)
        result.is_valid(raise_exception=True)
        data = result.validated_data
        post, publication = locked_publication(pk)
        if publication.state != Publication.State.RUNNING or publication.execution_id != data["execution_id"]:
            return Response({"retry": False})

        now = timezone.now()
        publication.lease_until = None
        if data["success"]:
            publication.state = Publication.State.PUBLISHED
            publication.provider_id = data.get("provider_id", "")
            publication.published_at = now
        elif publication.attempts < MAX_ATTEMPTS:
            publication.state = Publication.State.RETRYING
            publication.available_at = now + timedelta(seconds=2 ** publication.attempts)
        else:
            publication.state = Publication.State.FAILED

        publication.save()
        workflow.log(publication, publication.state, data.get("detail", ""))
        workflow.sync_publication_status(post)
        return Response({"retry": publication.state == Publication.State.RETRYING})
