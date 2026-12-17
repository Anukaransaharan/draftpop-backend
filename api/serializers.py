import re

from rest_framework import serializers


class PostBriefSerializer(serializers.Serializer):
    businessName = serializers.CharField(max_length=120)
    description = serializers.CharField(max_length=3000)
    topic = serializers.CharField(max_length=300)
    audience = serializers.CharField(max_length=300)
    tone = serializers.ChoiceField(
        choices=("Friendly", "Professional", "Casual", "Playful", "Bold", "Informative")
    )
    postCount = serializers.IntegerField(min_value=1, max_value=3)


class DraftFields(serializers.Serializer):
    caption = serializers.CharField(max_length=2200)
    hashtags = serializers.ListField(
        child=serializers.RegexField(r"^#\w{1,79}$"), max_length=30, required=False
    )
    cta = serializers.CharField(max_length=180, allow_blank=True, required=False)

    def validate_hashtags(self, value):
        if len({tag.casefold() for tag in value}) != len(value):
            raise serializers.ValidationError("Remove duplicate hashtags.")
        return value

    def validate(self, attrs):
        caption = attrs["caption"]
        cta = attrs.get("cta", "")
        hashtags = attrs.get("hashtags", [])
        inline_tags = re.findall(r"(?<!\w)#\w+", f"{caption}\n{cta}")
        tags = inline_tags + hashtags
        if len(tags) > 30:
            raise serializers.ValidationError("Use at most 30 hashtags across the post.")
        if len({tag.casefold() for tag in tags}) != len(tags):
            raise serializers.ValidationError("Remove duplicate hashtags across the post.")
        combined = "\n\n".join(filter(None, (caption, cta, " ".join(hashtags))))
        if len(combined) > 2200:
            raise serializers.ValidationError("Keep the full post under 2,200 characters.")
        return attrs
