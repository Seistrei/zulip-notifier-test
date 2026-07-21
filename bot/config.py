"""Configuration, loaded entirely from environment variables."""
import json
import os
from dataclasses import dataclass


class ConfigError(ValueError):
    pass


def _get_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _get_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


def _get_csv(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _load_user_map() -> dict:
    path = os.environ.get("USER_MAP_FILE", "").strip()
    inline = os.environ.get("USER_MAP_JSON", "").strip()
    if path:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    elif inline:
        try:
            raw = json.loads(inline)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"USER_MAP_JSON is not valid JSON: {exc}") from exc
    else:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError("the user map must be a JSON object of bitbucket-name -> zulip-email")
    return {str(key).casefold().strip(): str(value).strip() for key, value in raw.items()}


@dataclass(frozen=True)
class Config:
    zulip_site: str
    zulip_email: str
    zulip_api_key: str
    zulip_stream: str
    zulip_topic: str
    bitbucket_flavor: str
    bitbucket_base_url: str
    bitbucket_username: str
    bitbucket_token: str
    bitbucket_projects: tuple[str, ...]
    bitbucket_repos: tuple[str, ...]
    poll_interval: int
    state_file: str
    dry_run: bool
    notify_on_first_run: bool
    notify_new_reviewers: bool
    prune_days: int
    user_map: dict
    log_level: str

    @property
    def zulip_configured(self) -> bool:
        return bool(
            self.zulip_site
            and self.zulip_email
            and self.zulip_api_key
            and self.zulip_api_key != "changeme"
        )


def load_config() -> Config:
    flavor = os.environ.get("BITBUCKET_FLAVOR", "server").strip().lower()
    if flavor not in ("server", "cloud"):
        raise ConfigError("BITBUCKET_FLAVOR must be 'server' or 'cloud'")

    base_url = os.environ.get("BITBUCKET_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        if flavor == "server":
            raise ConfigError("BITBUCKET_BASE_URL is required when BITBUCKET_FLAVOR=server")
        base_url = "https://api.bitbucket.org"

    projects = _get_csv("BITBUCKET_PROJECTS")
    repos = _get_csv("BITBUCKET_REPOS")
    for repo in repos:
        if "/" not in repo:
            raise ConfigError(f"BITBUCKET_REPOS entries must look like PROJECT/slug, got {repo!r}")
    if not projects and not repos:
        raise ConfigError("set BITBUCKET_PROJECTS and/or BITBUCKET_REPOS so the bot knows what to poll")

    cfg = Config(
        zulip_site=os.environ.get("ZULIP_SITE", "").strip().rstrip("/"),
        zulip_email=os.environ.get("ZULIP_EMAIL", "").strip(),
        zulip_api_key=os.environ.get("ZULIP_API_KEY", "").strip(),
        zulip_stream=os.environ.get("ZULIP_STREAM", "").strip(),
        zulip_topic=os.environ.get("ZULIP_TOPIC", "PRs / {repo}").strip(),
        bitbucket_flavor=flavor,
        bitbucket_base_url=base_url,
        bitbucket_username=os.environ.get("BITBUCKET_USERNAME", "").strip(),
        bitbucket_token=os.environ.get("BITBUCKET_TOKEN", "").strip(),
        bitbucket_projects=projects,
        bitbucket_repos=repos,
        poll_interval=max(5, _get_int("POLL_INTERVAL_SECONDS", 300)),
        state_file=os.environ.get("STATE_FILE", "/data/state.json").strip(),
        dry_run=_get_bool("DRY_RUN", False),
        notify_on_first_run=_get_bool("NOTIFY_ON_FIRST_RUN", False),
        notify_new_reviewers=_get_bool("NOTIFY_NEW_REVIEWERS", True),
        prune_days=max(1, _get_int("PRUNE_DAYS", 30)),
        user_map=_load_user_map(),
        log_level=os.environ.get("LOG_LEVEL", "INFO").strip().upper(),
    )
    if not cfg.dry_run and not cfg.zulip_configured:
        raise ConfigError("ZULIP_SITE, ZULIP_EMAIL and ZULIP_API_KEY must all be set (or use DRY_RUN=true)")
    return cfg
