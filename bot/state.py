"""Persistent dedup state: which PRs we've seen and who was already notified.

Stored as one small JSON file (put it on a volume so restarts don't re-notify).
Each PR entry keeps first_seen/last_seen timestamps plus the list of recipients
that were successfully notified, so a partially failed cycle retries only the
recipients that were missed.
"""
import json
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class State:
    def __init__(self, path: str):
        self.path = path
        self._initialized = False
        self._prs: dict = {}

    @classmethod
    def load(cls, path: str) -> "State":
        state = cls(path)
        try:
            with open(path, encoding="utf-8") as fh:
                raw = json.load(fh)
            prs = raw.get("prs")
            if not isinstance(prs, dict):
                raise ValueError("missing 'prs' object")
            state._initialized = bool(raw.get("initialized"))
            state._prs = prs
        except FileNotFoundError:
            log.info("no state file at %s yet - treating this as the first run", path)
        except (json.JSONDecodeError, ValueError, OSError) as exc:
            backup = path + ".corrupt"
            try:
                os.replace(path, backup)
            except OSError:
                backup = "(could not back it up)"
            log.error(
                "state file %s was unreadable (%s); moved it to %s and starting fresh - "
                "first-run seeding will prevent a notification storm",
                path, exc, backup,
            )
        return state

    def save(self) -> None:
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".state-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"initialized": self._initialized, "prs": self._prs}, fh, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @property
    def initialized(self) -> bool:
        return self._initialized

    def mark_initialized(self) -> None:
        self._initialized = True

    def seen(self, key: str) -> bool:
        return key in self._prs

    def touch(self, key: str, now: datetime) -> None:
        entry = self._prs.setdefault(key, {"first_seen": now.isoformat(), "notified": []})
        entry["last_seen"] = now.isoformat()

    def notified(self, key: str) -> set:
        return set(self._prs.get(key, {}).get("notified", []))

    def mark_notified(self, key: str, recipient: str) -> None:
        entry = self._prs.get(key)
        if entry is None:
            return
        recipients = entry.setdefault("notified", [])
        if recipient not in recipients:
            recipients.append(recipient)

    def prune(self, now: datetime, max_age_days: int) -> int:
        """Drop PRs not seen open for a while, so the file can't grow forever.

        Age-based (rather than dropping anything absent from the last poll) so a
        repo that is temporarily unreachable doesn't cause re-notification when
        it comes back.
        """
        cutoff = now - timedelta(days=max_age_days)
        stale = []
        for key, entry in self._prs.items():
            try:
                if datetime.fromisoformat(entry["last_seen"]) < cutoff:
                    stale.append(key)
            except (KeyError, TypeError, ValueError):
                stale.append(key)
        for key in stale:
            del self._prs[key]
        return len(stale)
