from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from .models import Approval, Post, Publication, PublishingLog


ACTIVE = (Publication.State.QUEUED, Publication.State.RUNNING, Publication.State.RETRYING)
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


def cancel_publications(post, detail):
    active = post.publications.filter(revision=post.revision, state__in=ACTIVE)
    if active.filter(state=Publication.State.RUNNING).exists():
        raise Conflict("A mock publish is in progress. Try again when it finishes.")

    for publication in active:
        publication.state = Publication.State.CANCELED
        publication.save(update_fields=["state"])
        log(publication, "canceled", detail)


def update_draft(post, values):
    changes = {field: value for field, value in values.items() if getattr(post, field) != value}
    if not changes:
        return

    cancel_publications(post, "The post was edited before publishing.")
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
    states = {state for _, state in outcomes}
    published = {platform for platform, state in outcomes if state == Publication.State.PUBLISHED}
    failed = {platform for platform, state in outcomes if state == Publication.State.FAILED}
    if states.intersection(ACTIVE):
        post.status = Post.Status.SCHEDULED
    elif failed - published:
        post.status = Post.Status.FAILED
    elif published:
        post.status = Post.Status.PUBLISHED
    else:
        post.status = Post.Status.APPROVED
    post.save(update_fields=["status", "updated_at"])


def queue_publications(post, platforms, scheduled_for, simulation):
    if post.approved_revision != post.revision or post.status not in (
        Post.Status.APPROVED, Post.Status.SCHEDULED, Post.Status.PUBLISHED, Post.Status.FAILED,
    ):
        raise Conflict("Approve the current revision before mock publishing.")

    now = timezone.now()
    if scheduled_for and scheduled_for <= now:
        raise ValidationError({"scheduled_for": "Pick a time in the future."})
    if post.publications.filter(
        revision=post.revision, platform__in=platforms,
        state__in=(*ACTIVE, Publication.State.PUBLISHED),
    ).exists():
        raise Conflict("A selected platform already has a queued or completed publish for this revision.")

    for platform in platforms:
        publication = Publication.objects.create(
            post=post, revision=post.revision, platform=platform, simulation=simulation,
            scheduled_for=scheduled_for, available_at=scheduled_for or now,
            snapshot=snapshot(post), media_id=post.media_id,
        )
        log(publication, "queued", "Mock publishing requested.")
    sync_publication_status(post)
