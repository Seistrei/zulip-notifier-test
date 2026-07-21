"""Normalized data structures shared by both Bitbucket flavors."""
from dataclasses import dataclass


@dataclass(frozen=True)
class BitbucketUser:
    display_name: str
    # Server: the user's login name. Cloud: the nickname (may be empty).
    username: str = ""


@dataclass(frozen=True)
class PullRequest:
    repo: str  # "PROJECT/slug" (Server) or "workspace/slug" (Cloud)
    id: int
    title: str
    url: str
    author: BitbucketUser
    reviewers: tuple[BitbucketUser, ...]

    @property
    def key(self) -> str:
        """Stable identity used for dedup, e.g. "DEMO/backend#42"."""
        return f"{self.repo}#{self.id}"
