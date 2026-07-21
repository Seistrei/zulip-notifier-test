"""Match Bitbucket users to Zulip users by display name, with manual overrides."""
import logging

from bot.models import BitbucketUser

log = logging.getLogger(__name__)

# Names we've already warned about, so an unmatched reviewer on a long-lived PR
# doesn't produce the same warning every poll cycle.
_WARNED: set = set()


def _norm(value: str) -> str:
    return " ".join(value.split()).casefold()


def _warn_once(key: str, message: str, *args) -> None:
    if key not in _WARNED:
        _WARNED.add(key)
        log.warning(message, *args)


class UserMatcher:
    """Built fresh each cycle from the current Zulip user directory.

    Resolution order:
      1. explicit user map (Bitbucket username or display name -> Zulip email)
      2. unique case-insensitive display-name match
    Bots and deactivated accounts never match.
    """

    def __init__(self, members: list, overrides: dict):
        self._overrides = {_norm(key): value for key, value in overrides.items()}
        self._by_name: dict = {}
        self._by_email: dict = {}
        for member in members:
            if member.get("is_bot") or not member.get("is_active", True):
                continue
            self._by_name.setdefault(_norm(member.get("full_name", "")), []).append(member)
            for field in ("email", "delivery_email"):
                email = member.get(field)
                if email:
                    self._by_email[email.casefold()] = member

    def resolve(self, user: BitbucketUser):
        for candidate in (user.username, user.display_name):
            if not candidate:
                continue
            email = self._overrides.get(_norm(candidate))
            if email:
                member = self._by_email.get(email.casefold())
                if member is None:
                    _warn_once(
                        f"override:{candidate}",
                        "the user map points %r at %r, but no Zulip user has that email",
                        candidate, email,
                    )
                return member

        matches = self._by_name.get(_norm(user.display_name), [])
        if len(matches) == 1:
            return matches[0]
        if not matches:
            _warn_once(
                f"missing:{user.display_name}",
                "no Zulip user is named %r - add a user map entry to route their notifications",
                user.display_name,
            )
        else:
            _warn_once(
                f"ambiguous:{user.display_name}",
                "%d Zulip users are named %r - add a user map entry to disambiguate",
                len(matches), user.display_name,
            )
        return None
