"""Entry point: poll Bitbucket for open PRs, notify people on Zulip about new ones."""
import logging
import signal
import threading

from bot import notify
from bot.bitbucket import make_client
from bot.config import Config, ConfigError, load_config
from bot.matching import UserMatcher
from bot.state import State, utcnow
from bot.zulip_gateway import DryRunGateway, ZulipGateway

log = logging.getLogger("bot")

# Sentinel recipient marking "the stream announcement was posted" for a PR, so
# it shares the same per-recipient dedup/retry logic as DMs.
STREAM_RECIPIENT = "stream"


def build_gateway(cfg: Config):
    if cfg.dry_run:
        return DryRunGateway(ZulipGateway(cfg) if cfg.zulip_configured else None)
    return ZulipGateway(cfg)


def run_cycle(cfg: Config, bitbucket, gateway, state: State) -> None:
    now = utcnow()
    result = bitbucket.fetch_open_pull_requests()
    members = gateway.get_members()
    if not members:
        log.error("no Zulip users available; skipping this cycle (will retry)")
        return
    matcher = UserMatcher(members, cfg.user_map)

    first_run = not state.initialized
    new_count = dm_count = 0

    for pr in result.pull_requests:
        known = state.seen(pr.key)
        state.touch(pr.key, now)
        if not known:
            new_count += 1
        if first_run and not cfg.notify_on_first_run:
            # Seeding: record the backlog silently, and mark its current
            # recipients as handled so later cycles don't treat them as
            # pending. Reviewers added after this still get notified.
            if cfg.zulip_stream:
                state.mark_notified(pr.key, STREAM_RECIPIENT)
            for reviewer in pr.reviewers:
                member = matcher.resolve(reviewer)
                if member is not None:
                    state.mark_notified(pr.key, f"user:{member['user_id']}")
            continue
        if known and not cfg.notify_new_reviewers:
            continue

        already = state.notified(pr.key)
        if cfg.zulip_stream and STREAM_RECIPIENT not in already:
            topic = notify.stream_topic(cfg.zulip_topic, pr)
            if gateway.send_stream(cfg.zulip_stream, topic, notify.stream_announcement(pr)):
                state.mark_notified(pr.key, STREAM_RECIPIENT)
        for reviewer in pr.reviewers:
            member = matcher.resolve(reviewer)
            if member is None:
                continue
            recipient = f"user:{member['user_id']}"
            if recipient in already:
                continue
            if gateway.send_dm(member, notify.review_dm(pr)):
                state.mark_notified(pr.key, recipient)
                already.add(recipient)  # also guards duplicate reviewer entries on one PR
                dm_count += 1

    if first_run:
        if result.complete:
            state.mark_initialized()
            log.info(
                "first run: recorded %d already-open pull request(s) without notifying "
                "(set NOTIFY_ON_FIRST_RUN=true to change that)",
                len(result.pull_requests),
            )
        else:
            log.warning("first run left unseeded because some sources failed; will retry")

    pruned = state.prune(now, cfg.prune_days) if result.complete else 0
    state.save()
    log.info(
        "cycle done: %d open PR(s)%s, %d new, %d DM(s) sent%s",
        len(result.pull_requests),
        "" if result.complete else " (some sources unreachable)",
        new_count,
        dm_count,
        f", {pruned} pruned" if pruned else "",
    )


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    try:
        cfg = load_config()
    except ConfigError as exc:
        log.error("configuration problem: %s", exc)
        return 2
    logging.getLogger().setLevel(getattr(logging, cfg.log_level, logging.INFO))

    log.info(
        "polling %s (%s) every %ds | projects=%s repos=%s | dry_run=%s stream=%s state=%s",
        cfg.bitbucket_base_url,
        cfg.bitbucket_flavor,
        cfg.poll_interval,
        ",".join(cfg.bitbucket_projects) or "-",
        ",".join(cfg.bitbucket_repos) or "-",
        cfg.dry_run,
        cfg.zulip_stream or "-",
        cfg.state_file,
    )

    gateway = build_gateway(cfg)
    bitbucket = make_client(cfg)
    state = State.load(cfg.state_file)

    stop = threading.Event()

    def request_stop(signum, _frame):
        log.info("received signal %d, shutting down", signum)
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    while not stop.is_set():
        try:
            run_cycle(cfg, bitbucket, gateway, state)
        except Exception:
            log.exception("poll cycle failed; retrying in %ds", cfg.poll_interval)
        stop.wait(cfg.poll_interval)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
