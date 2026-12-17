from rest_framework import serializers

from api.serializers import DraftFields, PostBriefSerializer

from .models import Approval, Post, Publication, PublishingLog


class CreateDraft(DraftFields):
    brief = PostBriefSerializer()


class EditDraft(DraftFields):
    revision = serializers.IntegerField(min_value=1)


class RevisionInput(serializers.Serializer):
    revision = serializers.IntegerField(min_value=1)


class ReviewInput(RevisionInput):
    note = serializers.CharField(max_length=500, allow_blank=True, required=False)


class PublishInput(RevisionInput):
    platforms = serializers.ListField(
        child=serializers.ChoiceField(choices=Publication.Platform), min_length=1, max_length=2
    )
    scheduled_for = serializers.DateTimeField(required=False, allow_null=True)

    def validate_scheduled_for(self, value):
        if value is not None:
            raise serializers.ValidationError("Mock posts can only be published immediately.")
        return value

    def validate_platforms(self, value):
        return list(dict.fromkeys(value))


class ApprovalOutput(serializers.ModelSerializer):
    class Meta:
        model = Approval
        fields = ("id", "revision", "action", "note", "created_at")


class PublishingLogOutput(serializers.ModelSerializer):
    class Meta:
        model = PublishingLog
        fields = ("id", "event", "attempt", "detail", "created_at")


class PublicationOutput(serializers.ModelSerializer):
    logs = PublishingLogOutput(many=True)

    class Meta:
        model = Publication
        fields = (
            "id", "platform", "state", "revision", "scheduled_for", "attempts",
            "provider_id", "published_at", "created_at", "logs",
        )


class PostOutput(serializers.ModelSerializer):
    approvals = ApprovalOutput(many=True)
    publications = PublicationOutput(many=True)

    class Meta:
        model = Post
        fields = (
            "id", "brief", "caption", "hashtags", "cta", "media", "status", "revision",
            "approved_revision", "created_at", "updated_at", "approvals", "publications",
        )
