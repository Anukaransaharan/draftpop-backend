from django.utils import timezone
from rest_framework.exceptions import APIException

from .models import Approval, Post, Publication, PublishingLog
from .publishers import MockPublishError, publishers


REVIEWABLE = (Post.Status.DRAFT, Post.Status.REJECTED)


class Conflict(APIException):
    status_code = 409


def require_revision(post, revision):
    if post.revision != revision:
        raise Conflict("This post changed. Refresh it before trying again.")


def snapshot(post):
    return {"caption": post.caption, "hashtags": post.hashtags, "cta": post.cta}


def record_review(post, action, note=""):
    Approval.objects.create(
        post=post, revision=post.revision, action=action, note=note,
        snapshot={**snapshot(post), "media": str(post.media_id) if post.media_id else None},
    )


def log(publication, event, detail=""):
    PublishingLog.objects.create(
        publication=publication, event=event, attempt=publication.attempts, detail=detail,
    )


def update_draft(post, values):
    changes = {field: value for field, value in values.items() if getattr(post, field) != value}
    if not changes:
        return

    if post.status != Post.Status.DRAFT:
        record_review(post, "invalidated", "Editing requires a new approval.")
    for field, value in changes.items():
        setattr(post, field, value)
    post.revision += 1
    post.approved_revision = None
    post.status = Post.Status.DRAFT
    post.save()


def submit_post(post):
    if post.status not in REVIEWABLE:
        raise Conflict("Only drafts and rejected posts can be submitted for review.")
    post.status = Post.Status.PENDING
    post.save(update_fields=["status", "updated_at"])
    record_review(post, "submitted")


def decide(post, action, note):
    approved = action == "approve"
    if post.status != Post.Status.PENDING and not (approved and post.status in REVIEWABLE):
        raise Conflict("The current revision cannot receive this review decision.")
    post.approved_revision = post.revision if approved else None
    post.status = Post.Status.APPROVED if approved else Post.Status.REJECTED
    post.save(update_fields=["status", "approved_revision", "updated_at"])
    record_review(post, post.status, note)


def sync_publication_status(post):
    outcomes = list(post.publications.filter(revision=post.revision).values_list("platform", "state"))
    published = {platform for platform, state in outcomes if state == Publication.State.PUBLISHED}
    failed = {platform for platform, state in outcomes if state == Publication.State.FAILED}
    if failed - published:
        post.status = Post.Status.FAILED
    elif published:
        post.status = Post.Status.PUBLISHED
    else:
        post.status = Post.Status.APPROVED
    post.save(update_fields=["status", "updated_at"])


def publish_publications(post, platforms):
    if post.approved_revision != post.revision or post.status not in (
        Post.Status.APPROVED, Post.Status.PUBLISHED, Post.Status.FAILED,
    ):
        raise Conflict("Approve the current revision before mock publishing.")

    if post.publications.filter(
        revision=post.revision, platform__in=platforms,
        state=Publication.State.PUBLISHED,
    ).exists():
        raise Conflict("This revision was already published to one of the selected platforms.")

    for platform in platforms:
        publication = Publication(
            post=post, revision=post.revision, platform=platform,
            state=Publication.State.RUNNING, available_at=timezone.now(),
            snapshot=snapshot(post), media_id=post.media_id,
        )
        complete_publication(publication)
    sync_publication_status(post)


def complete_publication(publication):
    publication.attempts += 1
    try:
        publication.provider_id = publishers[publication.platform].publish(publication)
    except MockPublishError as error:
        publication.state = Publication.State.FAILED
        detail = str(error)
    else:
        publication.state = Publication.State.PUBLISHED
        publication.published_at = timezone.now()
        detail = "Mock publishing completed."

    publication.save()
    log(publication, publication.state, detail)
