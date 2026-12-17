from hashlib import sha256

from .models import Publication


class MockPublishError(Exception):
    pass


class MockPublisher:
    def __init__(self, platform):
        self.platform = platform

    def publish(self, publication):
        post = publication.snapshot
        caption = post["caption"].strip()
        if not caption:
            raise MockPublishError("The mock post needs a caption.")

        content = "\n\n".join(filter(None, (caption, post["cta"], " ".join(post["hashtags"]))))
        digest = sha256(content.encode())
        if publication.media_id:
            digest.update(publication.media.data)
        return f"mock-{self.platform}-{publication.id}-{digest.hexdigest()[:12]}"


publishers = {platform: MockPublisher(platform) for platform in Publication.Platform}
