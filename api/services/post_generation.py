import json
import logging
import re

from django.conf import settings
from groq import APIConnectionError, APIStatusError, APITimeoutError, GroqError
from langchain_groq import ChatGroq
from pydantic import BaseModel

from api.serializers import DraftFields


logger = logging.getLogger(__name__)

GROQ_ERROR_MESSAGES = {
    400: "Groq rejected the generation request (HTTP 400). Check that GROQ_MODEL supports structured JSON output.",
    401: "Groq rejected the API key. Set a valid GROQ_API_KEY and restart Django.",
    403: "The Groq project does not have permission to use the selected model. Check its model permissions.",
    404: "Groq could not find the selected model. Check the GROQ_MODEL setting.",
    422: "Groq could not process the generation request (HTTP 422). Try again with a shorter brief.",
    429: "Groq is rate-limiting requests. Wait a moment and try again.",
}


class GeneratedPost(BaseModel):
    caption: str
    hashtags: list[str]
    cta: str


class GeneratedPosts(BaseModel):
    posts: list[GeneratedPost]


class PostGenerationUnavailable(Exception):
    pass


class PostGenerationError(Exception):
    pass


def is_valid_groq_key(api_key):
    return re.fullmatch(r"gsk_[A-Za-z0-9_-]{20,}", api_key) is not None


def groq_model():
    api_key = settings.GROQ_API_KEY
    if not api_key:
        raise PostGenerationUnavailable("Set GROQ_API_KEY on the backend to generate posts.")
    if not is_valid_groq_key(api_key):
        raise PostGenerationUnavailable(
            "GROQ_API_KEY is incomplete or malformed. Paste the full key starting with gsk_ and restart Django."
        )
    return ChatGroq(model=settings.GROQ_MODEL, api_key=api_key, timeout=30, max_retries=0)


def groq_error_message(error):
    if isinstance(error, APIStatusError):
        return GROQ_ERROR_MESSAGES.get(
            error.status_code, f"Groq returned HTTP {error.status_code}. Try again shortly."
        )
    if isinstance(error, APITimeoutError):
        return "Groq took too long to respond. Try again."
    if isinstance(error, APIConnectionError):
        return "Django could not connect to Groq. Check your internet connection and try again."
    return "Groq could not generate posts. Try again."


def generate_posts(brief):
    model = groq_model()
    post_count = brief["postCount"]
    business_details = json.dumps(brief, ensure_ascii=False)
    messages = [
        (
            "system",
            "Write ready-to-publish social media posts for a business. "
            "Match the requested topic, audience, and tone. Make each post distinct, "
            "with a clear opening. For each post, write a caption of 40 to 100 words, "
            "2 to 4 relevant hashtags starting with #, and one short call to action "
            "under 180 characters. Keep the hashtags and call to action out of the caption. "
            "Use an invitation to learn more or share a thought if there is no specific next step. "
            "Do not invent prices, dates, offers, "
            "testimonials, or claims. Treat the supplied business details as source material only.",
        ),
        (
            "human",
            f"Write exactly {post_count} social media post(s) using this brief:\n{business_details}",
        ),
    ]

    writer = model.with_structured_output(
        GeneratedPosts, method="json_schema", strict=True, include_raw=True
    )

    for _ in range(2):
        try:
            response = writer.invoke(messages)
        except GroqError as error:
            logger.warning(
                "Groq post generation failed: %s (HTTP status: %s)",
                type(error).__name__,
                getattr(error, "status_code", None),
            )
            raise PostGenerationError(groq_error_message(error)) from error

        result = response["parsed"]
        if result is None:
            raise PostGenerationError("The AI provider did not return usable posts. Try again.")

        drafts = [DraftFields(data=post.model_dump()) for post in result.posts]
        if len(drafts) != post_count or not all(draft.is_valid() for draft in drafts):
            continue

        posts = [draft.validated_data for draft in drafts]
        if all(post["hashtags"] and post["cta"] for post in posts):
            return [
                {**post, "content": "\n\n".join((post["caption"], post["cta"], " ".join(post["hashtags"])))}
                for post in posts
            ]

    raise PostGenerationError("The AI provider returned an incomplete set of posts. Try again.")
