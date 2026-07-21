"""Bitbucket REST clients (Server/Data Center and Cloud), normalized to PullRequest."""
import logging
from dataclasses import dataclass

import requests

from bot.config import Config
from bot.models import BitbucketUser, PullRequest

log = logging.getLogger(__name__)
TIMEOUT = 20


@dataclass
class FetchResult:
    pull_requests: list
    # False if any configured project or repo could not be fetched this cycle.
    # The caller uses this to hold off on first-run seeding and pruning, so a
    # flaky source can't cause missed or duplicate notifications.
    complete: bool


def make_client(cfg: Config):
    if cfg.bitbucket_flavor == "cloud":
        return BitbucketCloudClient(cfg)
    return BitbucketServerClient(cfg)


class _BaseClient:
    def __init__(self, cfg: Config):
        self._cfg = cfg
        self._session = requests.Session()
        self._session.headers["Accept"] = "application/json"
        if cfg.bitbucket_username:
            self._session.auth = (cfg.bitbucket_username, cfg.bitbucket_token)
        elif cfg.bitbucket_token:
            self._session.headers["Authorization"] = f"Bearer {cfg.bitbucket_token}"

    def _get(self, url: str, params=None) -> dict:
        response = self._session.get(url, params=params, timeout=TIMEOUT)
        response.raise_for_status()
        return response.json()

    def fetch_open_pull_requests(self) -> FetchResult:
        complete = True
        repos: list = []
        for project in self._cfg.bitbucket_projects:
            try:
                repos.extend(self._list_repos(project))
            except requests.RequestException as exc:
                log.warning("could not list repos for %r: %s", project, exc)
                complete = False
        repos.extend(self._cfg.bitbucket_repos)

        pull_requests: list = []
        for repo in dict.fromkeys(repos):  # preserves order, drops duplicates
            try:
                pull_requests.extend(self._open_prs(repo))
            except requests.RequestException as exc:
                log.warning("could not fetch pull requests for %r: %s", repo, exc)
                complete = False
        return FetchResult(pull_requests, complete)


class BitbucketServerClient(_BaseClient):
    """Self-hosted Bitbucket Server / Data Center (REST API 1.0)."""

    def _api(self, path: str) -> str:
        return f"{self._cfg.bitbucket_base_url}/rest/api/1.0{path}"

    def _paged(self, url: str, params=None):
        params = dict(params or {})
        params.setdefault("limit", 100)
        start = 0
        while True:
            params["start"] = start
            page = self._get(url, params)
            yield from page.get("values", [])
            if page.get("isLastPage", True):
                return
            start = page.get("nextPageStart")
            if start is None:
                return

    def _list_repos(self, project: str) -> list:
        return [
            f"{project}/{repo['slug']}"
            for repo in self._paged(self._api(f"/projects/{project}/repos"))
        ]

    def _open_prs(self, repo: str) -> list:
        project, slug = repo.split("/", 1)
        url = self._api(f"/projects/{project}/repos/{slug}/pull-requests")
        return [self._parse(repo, raw) for raw in self._paged(url, {"state": "OPEN"})]

    def _parse(self, repo: str, raw: dict) -> PullRequest:
        project, slug = repo.split("/", 1)
        links = (raw.get("links") or {}).get("self") or [{}]
        url = links[0].get("href") or (
            f"{self._cfg.bitbucket_base_url}/projects/{project}/repos/{slug}"
            f"/pull-requests/{raw['id']}"
        )
        return PullRequest(
            repo=repo,
            id=raw["id"],
            title=raw.get("title", "(no title)"),
            url=url,
            author=_server_user((raw.get("author") or {}).get("user") or {}),
            reviewers=tuple(
                _server_user(reviewer.get("user") or {})
                for reviewer in raw.get("reviewers", [])
            ),
        )


class BitbucketCloudClient(_BaseClient):
    """bitbucket.org (REST API 2.0). BITBUCKET_PROJECTS holds workspace ids here."""

    def _paged(self, url: str, params=None):
        while url:
            page = self._get(url, params)
            params = None  # the "next" link already carries the query string
            yield from page.get("values", [])
            url = page.get("next")

    def _list_repos(self, workspace: str) -> list:
        url = f"{self._cfg.bitbucket_base_url}/2.0/repositories/{workspace}"
        return [repo["full_name"] for repo in self._paged(url, {"pagelen": 100})]

    def _open_prs(self, repo: str) -> list:
        url = f"{self._cfg.bitbucket_base_url}/2.0/repositories/{repo}/pullrequests"
        # The list endpoint omits reviewers by default; "+values.reviewers"
        # adds them without dropping the default fields.
        params = {"state": "OPEN", "pagelen": 50, "fields": "+values.reviewers"}
        return [self._parse(repo, raw) for raw in self._paged(url, params)]

    def _parse(self, repo: str, raw: dict) -> PullRequest:
        url = ((raw.get("links") or {}).get("html") or {}).get("href") or (
            f"https://bitbucket.org/{repo}/pull-requests/{raw['id']}"
        )
        return PullRequest(
            repo=repo,
            id=raw["id"],
            title=raw.get("title", "(no title)"),
            url=url,
            author=_cloud_user(raw.get("author") or {}),
            reviewers=tuple(_cloud_user(reviewer) for reviewer in raw.get("reviewers") or []),
        )


def _server_user(raw: dict) -> BitbucketUser:
    return BitbucketUser(
        display_name=raw.get("displayName") or raw.get("name") or "someone",
        username=raw.get("name") or "",
    )


def _cloud_user(raw: dict) -> BitbucketUser:
    return BitbucketUser(
        display_name=raw.get("display_name") or raw.get("nickname") or "someone",
        username=raw.get("nickname") or "",
    )
