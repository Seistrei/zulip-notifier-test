"""Thin wrapper around the Zulip API, plus a dry-run stand-in."""
import logging

log = logging.getLogger(__name__)


class ZulipGateway:
    def __init__(self, cfg):
        import zulip  # imported lazily so dry runs and tests need no credentials

        self._client = zulip.Client(
            email=cfg.zulip_email, api_key=cfg.zulip_api_key, site=cfg.zulip_site
        )

    def get_members(self) -> list:
        response = self._client.get_users()
        if response.get("result") != "success":
            log.error("could not fetch Zulip users: %s", response.get("msg", response))
            return []
        return response.get("members", [])

    def send_dm(self, member: dict, content: str) -> bool:
        response = self._client.send_message(
            {"type": "private", "to": [member["user_id"]], "content": content}
        )
        return self._check(response, f"DM to {member.get('full_name', member['user_id'])}")

    def send_stream(self, stream: str, topic: str, content: str) -> bool:
        response = self._client.send_message(
            {"type": "stream", "to": stream, "topic": topic, "content": content}
        )
        return self._check(response, f"message to #{stream}")

    @staticmethod
    def _check(response: dict, what: str) -> bool:
        if response.get("result") == "success":
            return True
        log.error("could not send %s: %s", what, response.get("msg", response))
        return False


# Matches the people in mock/data/pull_requests.json so the credential-free
# demo exercises the whole pipeline, including name matching.
DEMO_MEMBERS = [
    {"user_id": 1001, "full_name": "Dana Developer", "email": "dana@example.com",
     "is_bot": False, "is_active": True},
    {"user_id": 1002, "full_name": "Alex Reviewer", "email": "alex@example.com",
     "is_bot": False, "is_active": True},
    {"user_id": 1003, "full_name": "Riley Reviewer", "email": "riley@example.com",
     "is_bot": False, "is_active": True},
    {"user_id": 1004, "full_name": "Sam Coder", "email": "sam@example.com",
     "is_bot": False, "is_active": True},
]


class DryRunGateway:
    """Logs what would be sent instead of sending it.

    Uses the real Zulip directory when credentials are configured (to test
    name matching against real users), otherwise a built-in demo directory.
    """

    def __init__(self, real):
        self._real = real
        if real is None:
            log.info("dry run without Zulip credentials - using the built-in demo user directory")

    def get_members(self) -> list:
        return self._real.get_members() if self._real else list(DEMO_MEMBERS)

    def send_dm(self, member: dict, content: str) -> bool:
        log.info("[DRY RUN] would DM %s: %s", member.get("full_name", member["user_id"]), content)
        return True

    def send_stream(self, stream: str, topic: str, content: str) -> bool:
        log.info("[DRY RUN] would post to #%s > %s: %s", stream, topic, content)
        return True
