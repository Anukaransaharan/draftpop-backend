import uuid

from django.db import models


class Media(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.CharField(max_length=80, db_index=True)
    content_type = models.CharField(max_length=32)
    name = models.CharField(max_length=255)
    data = models.BinaryField()


class Post(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft"
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"
        SCHEDULED = "scheduled"
        PUBLISHED = "published"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.CharField(max_length=80, db_index=True)
    brief = models.JSONField()
    caption = models.TextField()
    hashtags = models.JSONField(default=list)
    cta = models.CharField(max_length=180, blank=True)
    media = models.ForeignKey(Media, null=True, blank=True, on_delete=models.PROTECT)
    revision = models.PositiveIntegerField(default=1)
    approved_revision = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class Approval(models.Model):
    post = models.ForeignKey(Post, related_name="approvals", on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    action = models.CharField(max_length=16)
    note = models.CharField(max_length=500, blank=True)
    snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)


class Publication(models.Model):
    class State(models.TextChoices):
        QUEUED = "queued"
        RUNNING = "running"
        RETRYING = "retrying"
        PUBLISHED = "published"
        FAILED = "failed"
        CANCELED = "canceled"

    class Platform(models.TextChoices):
        FACEBOOK = "facebook"
        INSTAGRAM = "instagram"

    class Simulation(models.TextChoices):
        NONE = "none"
        ONCE = "once"
        ALWAYS = "always"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    post = models.ForeignKey(Post, related_name="publications", on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    platform = models.CharField(max_length=12, choices=Platform)
    state = models.CharField(max_length=12, choices=State, default=State.QUEUED)
    simulation = models.CharField(max_length=8, choices=Simulation, default=Simulation.NONE)
    snapshot = models.JSONField()
    media = models.ForeignKey(Media, null=True, blank=True, on_delete=models.PROTECT)
    scheduled_for = models.DateTimeField(null=True, blank=True)
    available_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    execution_id = models.UUIDField(null=True, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    provider_id = models.CharField(max_length=160, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PublishingLog(models.Model):
    publication = models.ForeignKey(Publication, related_name="logs", on_delete=models.CASCADE)
    event = models.CharField(max_length=16)
    attempt = models.PositiveSmallIntegerField(default=0)
    detail = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
