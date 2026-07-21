"""End-to-end tests of run_cycle's dedup behavior, with fake Bitbucket/Zulip."""
from dataclasses import replace

from bot.bitbucket import FetchResult
from bot.config import Config
from bot.main import run_cycle
from bot.models import BitbucketUser, PullRequest
from bot.state import State

ALEX = BitbucketUser("Alex Reviewer", "areviewer")
RILEY = BitbucketUser("Riley Reviewer", "rreviewer")
DANA = BitbucketUser("Dana Developer", "ddeveloper")

MEMBERS = [
    {"user_id": 1, "full_name": "Alex Reviewer", "email": "alex@example.com",
     "is_bot": False, "is_active": True},
    {"user_id": 2, "full_name": "Riley Reviewer", "email": "riley@example.com",
     "is_bot": False, "is_active": True},
]


def pr(pr_id, reviewers=(ALEX,)):
    return PullRequest(
        repo="DEMO/backend", id=pr_id, title=f"PR {pr_id}",
        url=f"http://example.com/{pr_id}", author=DANA, reviewers=tuple(reviewers),
    )


def config(tmp_path, **overrides) -> Config:
    cfg = Config(
        zulip_site="", zulip_email="", zulip_api_key="",
        zulip_stream="engineering", zulip_topic="PRs / {repo}",
        bitbucket_flavor="server", bitbucket_base_url="http://example.com",
        bitbucket_username="", bitbucket_token="",
        bitbucket_projects=("DEMO",), bitbucket_repos=(),
        poll_interval=300, state_file=str(tmp_path / "state.json"),
        dry_run=True, notify_on_first_run=False, notify_new_reviewers=True,
        prune_days=30, user_map={}, log_level="INFO",
    )
    return replace(cfg, **overrides)


class FakeBitbucket:
    def __init__(self, prs, complete=True):
        self.result = FetchResult(list(prs), complete)

    def fetch_open_pull_requests(self):
        return self.result


class FakeGateway:
    def __init__(self, fail_dms_to=()):
        self.dms = []
        self.streams = []
        self.fail_dms_to = set(fail_dms_to)

    def get_members(self):
        return MEMBERS

    def send_dm(self, member, content):
        if member["full_name"] in self.fail_dms_to:
            return False
        self.dms.append((member["full_name"], content))
        return True

    def send_stream(self, stream, topic, content):
        self.streams.append((stream, topic, content))
        return True


def test_first_run_seeds_silently_and_stays_silent(tmp_path):
    cfg = config(tmp_path)
    state = State.load(cfg.state_file)
    bitbucket = FakeBitbucket([pr(1), pr(2, reviewers=(ALEX, RILEY))])

    first = FakeGateway()
    run_cycle(cfg, bitbucket, first, state)
    assert first.dms == [] and first.streams == []
    assert state.initialized

    # The regression this guards against: the cycle after seeding must not
    # treat the seeded backlog as "pending" and blast everyone.
    second = FakeGateway()
    run_cycle(cfg, bitbucket, second, state)
    assert second.dms == [] and second.streams == []


def test_new_pr_notifies_stream_and_each_reviewer_once(tmp_path):
    cfg = config(tmp_path)
    state = State.load(cfg.state_file)
    run_cycle(cfg, FakeBitbucket([pr(1)]), FakeGateway(), state)  # seed

    gateway = FakeGateway()
    bitbucket = FakeBitbucket([pr(1), pr(2, reviewers=(ALEX, RILEY))])
    run_cycle(cfg, bitbucket, gateway, state)
    assert sorted(name for name, _ in gateway.dms) == ["Alex Reviewer", "Riley Reviewer"]
    assert len(gateway.streams) == 1

    # Same poll result again: everything already handled.
    again = FakeGateway()
    run_cycle(cfg, bitbucket, again, state)
    assert again.dms == [] and again.streams == []


def test_reviewer_added_later_gets_notified(tmp_path):
    cfg = config(tmp_path)
    state = State.load(cfg.state_file)
    run_cycle(cfg, FakeBitbucket([pr(1)]), FakeGateway(), state)  # seed with Alex only

    gateway = FakeGateway()
    run_cycle(cfg, FakeBitbucket([pr(1, reviewers=(ALEX, RILEY))]), gateway, state)
    assert [name for name, _ in gateway.dms] == ["Riley Reviewer"]
    assert gateway.streams == []  # the PR itself was already announced/seeded


def test_failed_dm_is_retried_without_duplicating_successes(tmp_path):
    cfg = config(tmp_path, zulip_stream="")
    state = State.load(cfg.state_file)
    run_cycle(cfg, FakeBitbucket([]), FakeGateway(), state)  # seed empty

    bitbucket = FakeBitbucket([pr(1, reviewers=(ALEX, RILEY))])
    flaky = FakeGateway(fail_dms_to={"Riley Reviewer"})
    run_cycle(cfg, bitbucket, flaky, state)
    assert [name for name, _ in flaky.dms] == ["Alex Reviewer"]

    recovered = FakeGateway()
    run_cycle(cfg, bitbucket, recovered, state)
    assert [name for name, _ in recovered.dms] == ["Riley Reviewer"]


def test_incomplete_fetch_never_seeds(tmp_path):
    cfg = config(tmp_path)
    state = State.load(cfg.state_file)
    run_cycle(cfg, FakeBitbucket([pr(1)], complete=False), FakeGateway(), state)
    assert not state.initialized

    # Once the fetch is complete, seeding happens (still silently).
    gateway = FakeGateway()
    run_cycle(cfg, FakeBitbucket([pr(1)]), gateway, state)
    assert state.initialized
    assert gateway.dms == [] and gateway.streams == []
