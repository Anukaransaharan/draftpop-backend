from io import BytesIO
from uuid import uuid4

from django.db import transaction
from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from api.services.post_generation import PostGenerationError, PostGenerationUnavailable, generate_posts

from . import workflow
from .claims import ClaimCheckUnavailable, check_claims
from .models import Media, Post
from .serializers import CreateDraft, EditDraft, PostOutput, PublishInput, ReviewInput, RevisionInput


IMAGE_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def workspace(request):
    if request.user.is_authenticated:
        return f"account-{request.user.pk}"
    owner = request.session.get("draftpop_workspace")
    if owner is None:
        owner = str(uuid4())
        request.session["draftpop_workspace"] = owner
    return owner


def read_input(serializer, request):
    data = serializer(data=request.data)
    data.is_valid(raise_exception=True)
    return data.validated_data


def get_post(request, pk, lock=False):
    posts = Post.objects.filter(owner=workspace(request))
    return get_object_or_404(posts.select_for_update() if lock else posts, pk=pk)


@method_decorator(csrf_protect, name="dispatch")
class WorkspaceView(APIView):
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


class PostsView(WorkspaceView):
    def get(self, request):
        posts = Post.objects.filter(owner=workspace(request)).order_by("-updated_at")
        posts = posts.prefetch_related("approvals", "publications__logs")
        return Response({"posts": PostOutput(posts, many=True).data, "csrfToken": get_token(request)})

    def post(self, request):
        draft = read_input(CreateDraft, request)
        post = Post.objects.create(owner=workspace(request), **draft)
        return Response(PostOutput(post).data, status=201)


class DraftView(WorkspaceView):
    @transaction.atomic
    def patch(self, request, pk):
        draft = read_input(EditDraft, request)
        post = get_post(request, pk, lock=True)
        workflow.require_revision(post, draft.pop("revision"))
        workflow.update_draft(post, draft)
        return Response(PostOutput(post).data)


class RegenerateView(WorkspaceView):
    def post(self, request, pk):
        revision = read_input(RevisionInput, request)["revision"]
        post = get_post(request, pk)
        workflow.require_revision(post, revision)
        try:
            generated = generate_posts({**post.brief, "postCount": 1})
        except PostGenerationUnavailable as error:
            return Response({"detail": str(error)}, status=503)
        except PostGenerationError as error:
            return Response({"detail": str(error)}, status=502)

        changes = {field: generated[0][field] for field in ("caption", "hashtags", "cta")}
        with transaction.atomic():
            post = get_post(request, pk, lock=True)
            workflow.require_revision(post, revision)
            workflow.update_draft(post, changes)
            return Response(PostOutput(post).data)


class ReviewView(WorkspaceView):
    def post(self, request, pk, action):
        data = read_input(ReviewInput, request)
        if action == "submit":
            post = get_post(request, pk)
            workflow.require_revision(post, data["revision"])
            if post.status not in workflow.REVIEWABLE:
                raise workflow.Conflict("Only drafts and rejected posts can be submitted for review.")
            draft_status = post.status
            try:
                issues = check_claims(post.brief, workflow.snapshot(post))
            except ClaimCheckUnavailable:
                return Response({"detail": "Claim validation is unavailable. Try again before submitting."}, status=503)
            if issues:
                return Response({"detail": "The claim check found issues.", "issues": issues}, status=422)

        with transaction.atomic():
            post = get_post(request, pk, lock=True)
            workflow.require_revision(post, data["revision"])
            if action == "submit":
                if post.status != draft_status:
                    raise workflow.Conflict("The review status changed. Refresh the post and try again.")
                workflow.submit_post(post)
            else:
                workflow.decide(post, action, data.get("note", ""))
            return Response(PostOutput(post).data)


class PublishView(WorkspaceView):
    @transaction.atomic
    def post(self, request, pk):
        data = read_input(PublishInput, request)
        post = get_post(request, pk, lock=True)
        workflow.require_revision(post, data["revision"])
        workflow.queue_publications(post, data["platforms"], data.get("scheduled_for"), data["simulation"])
        return Response(PostOutput(post).data, status=202)


class CancelPublishView(WorkspaceView):
    @transaction.atomic
    def post(self, request, pk):
        data = read_input(RevisionInput, request)
        post = get_post(request, pk, lock=True)
        workflow.require_revision(post, data["revision"])
        if post.status != Post.Status.SCHEDULED:
            raise workflow.Conflict("There is no scheduled publication for this revision.")
        workflow.cancel_publications(post, "Canceled in the dashboard.")
        workflow.sync_publication_status(post)
        return Response(PostOutput(post).data)


class MediaUploadView(WorkspaceView):
    parser_classes = [MultiPartParser]

    @transaction.atomic
    def post(self, request, pk):
        data = read_input(RevisionInput, request)
        post = get_post(request, pk, lock=True)
        workflow.require_revision(post, data["revision"])
        upload = request.FILES.get("image")
        if upload is None or upload.size > 5 * 1024 * 1024:
            raise serializers.ValidationError({"image": "Choose an image no larger than 5 MB."})

        content = upload.read()
        try:
            with Image.open(BytesIO(content)) as image:
                content_type = IMAGE_FORMATS.get(image.format)
                if not content_type or max(image.size) > 6000:
                    raise ValueError
                image.verify()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
            raise serializers.ValidationError({"image": "Choose a valid JPEG, PNG or WebP image up to 6,000 pixels per side."})

        media = Media.objects.create(owner=post.owner, content_type=content_type, name=upload.name, data=content)
        workflow.update_draft(post, {"media_id": media.id})
        return Response(PostOutput(post).data)

    @transaction.atomic
    def delete(self, request, pk):
        post = get_post(request, pk, lock=True)
        workflow.require_revision(post, read_input(RevisionInput, request)["revision"])
        workflow.update_draft(post, {"media_id": None})
        return Response(PostOutput(post).data)


class MediaView(WorkspaceView):
    def get(self, request, pk):
        media = get_object_or_404(Media, pk=pk, owner=workspace(request))
        response = HttpResponse(bytes(media.data), content_type=media.content_type)
        response["Cache-Control"] = "private, no-store"
        return response
