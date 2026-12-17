from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Post, Publication
from .publishers import MockPublishError


class ApprovalWorkflowTests(TestCase):
    client_class = APIClient

    def setUp(self):
        self.brief = {
            "businessName": "Example Coffee",
            "description": "An independent coffee shop.",
            "topic": "Coffee",
            "audience": "Local customers",
            "tone": "Friendly",
            "postCount": 1,
        }
        self.client.get("/api/posts/")

    def draft(self, caption="Come by for a coffee."):
        response = self.client.post("/api/posts/", {"brief": self.brief, "caption": caption}, format="json")
        self.assertEqual(response.status_code, 201)
        return response.json()

    def action(self, post, action, **fields):
        data = {"revision": post["revision"], **fields}
        return self.client.post(f"/api/posts/{post['id']}/{action}/", data, format="json")

    def test_approval_is_specific_to_the_unchanged_revision(self):
        post = self.draft()
        self.assertEqual(self.action(post, "publish", platforms=["facebook"]).status_code, 409)
        with patch("posts.views.check_claims", return_value=[]):
            self.assertEqual(self.action(post, "submit").status_code, 200)
        self.assertEqual(self.action(post, "approve").status_code, 200)
        self.assertEqual(self.action(post, "publish", platforms=["facebook"]).status_code, 200)

        result = self.client.patch(f"/api/posts/{post['id']}/", {
            "revision": post["revision"], "caption": "Meet us for coffee."
        }, format="json")
        self.assertEqual(result.status_code, 200)
        edited = result.json()
        self.assertEqual(edited["status"], Post.Status.DRAFT)
        self.assertIsNone(edited["approved_revision"])
        self.assertEqual(edited["publications"][0]["state"], Publication.State.PUBLISHED)
        self.assertEqual(edited["approvals"][-1]["action"], "invalidated")
        self.assertEqual(self.action(edited, "publish", platforms=["facebook"]).status_code, 409)

    def test_unsupported_claims_keep_the_post_out_of_review(self):
        post = self.draft("Get 50% off your coffee.")
        response = self.action(post, "submit")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["issues"][0]["field"], "caption")
        self.assertEqual(Post.objects.get(pk=post["id"]).status, Post.Status.DRAFT)
        self.assertEqual(self.action(post, "approve").json()["status"], Post.Status.APPROVED)

    def test_direct_approval_enables_text_only_instagram_and_facebook(self):
        post = self.draft()
        self.assertEqual(self.action(post, "publish", platforms=["instagram"]).status_code, 409)
        with patch("posts.views.check_claims", return_value=[]) as validate:
            approved = self.action(post, "approve")
        validate.assert_not_called()
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["status"], Post.Status.APPROVED)
        self.assertEqual(approved.json()["approved_revision"], post["revision"])
        self.assertEqual([entry["action"] for entry in approved.json()["approvals"]], ["approved"])
        for platform in ("instagram", "facebook"):
            response = self.action(post, "publish", platforms=[platform])
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["status"], Post.Status.PUBLISHED)
            publication = Publication.objects.get(post_id=post["id"], platform=platform)
            self.assertEqual(publication.state, Publication.State.PUBLISHED)
            self.assertIsNotNone(publication.published_at)
        self.assertEqual(self.action(post, "publish", platforms=["facebook"]).status_code, 409)
        publications = Publication.objects.filter(post_id=post["id"])
        self.assertEqual(publications.filter(media__isnull=True).count(), 2)

    def test_future_publish_is_rejected_without_publishing_now(self):
        post = self.draft()
        self.assertEqual(self.action(post, "approve").status_code, 200)
        scheduled_for = (timezone.now() + timedelta(hours=1)).isoformat()
        response = self.action(post, "publish", platforms=["facebook"], scheduled_for=scheduled_for)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Publication.objects.filter(post_id=post["id"]).exists())

    def test_immediate_publish_failure_is_recorded(self):
        post = self.draft()
        self.assertEqual(self.action(post, "approve").status_code, 200)
        with patch("posts.publishers.MockPublisher.publish", side_effect=MockPublishError("Mock failure.")):
            response = self.action(post, "publish", platforms=["facebook"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], Post.Status.FAILED)
        publication = Publication.objects.get(post_id=post["id"])
        self.assertEqual(publication.logs.get().detail, "Mock failure.")

    def test_regeneration_saves_all_generated_fields_and_clears_approval(self):
        post = self.draft()
        with patch("posts.views.check_claims", return_value=[]):
            self.assertEqual(self.action(post, "submit").status_code, 200)
        self.assertEqual(self.action(post, "approve").status_code, 200)

        generated = {"caption": "Enjoy coffee with us.", "hashtags": ["#LocalCoffee"], "cta": "Stop by for a cup."}
        with patch("posts.views.generate_posts", return_value=[generated]):
            response = self.action(post, "regenerate")
        self.assertEqual(response.status_code, 200)
        saved = Post.objects.get(pk=post["id"])
        self.assertEqual(saved.status, Post.Status.DRAFT)
        self.assertIsNone(saved.approved_revision)
        self.assertEqual(saved.caption, generated["caption"])
        self.assertEqual(saved.hashtags, generated["hashtags"])
        self.assertEqual(saved.cta, generated["cta"])

    def test_workspace_isolation_and_csrf(self):
        post = self.draft()
        stranger = APIClient()
        self.assertEqual(stranger.get("/api/posts/").json()["posts"], [])
        self.assertEqual(stranger.post(f"/api/posts/{post['id']}/approve/", {"revision": 1}, format="json").status_code, 404)

        browser = APIClient(enforce_csrf_checks=True)
        token = browser.get("/api/posts/").json()["csrfToken"]
        draft = {"brief": self.brief, "caption": "Come by for a coffee."}
        self.assertEqual(browser.post("/api/posts/", draft, format="json").status_code, 403)
        self.assertEqual(browser.post("/api/posts/", draft, format="json", HTTP_X_CSRFTOKEN=token).status_code, 201)
