# Zulip PR Notifier

A sample Zulip bot, running entirely in Docker, that watches Bitbucket for
**newly opened pull requests** and:

- **DMs each requested reviewer** on Zulip ("Dana opened DEMO/backend #3 … and
  asked for your review"), matching Bitbucket display names to Zulip full
  names (with a manual override map for names that don't line up), and
- optionally **announces the PR to a stream/channel** (one topic per repo).

Point the env vars at your real Bitbucket and Zulip and it does the same thing
at work. Until then, it ships with a **mock Bitbucket container** and a
**dry-run mode**, so you can watch the whole flow locally with zero real
credentials.

## Why polling (and not webhooks)?

Both work; this sample polls (default every 5 minutes) because:

| | Polling (this repo) | Webhooks |
|---|---|---|
| Network | Outbound HTTPS only — same access your current "list PRs" bot already has | Bitbucket must be able to reach the bot: inbound port, DNS/TLS, firewall rules |
| Setup | Env vars only | A Bitbucket admin must configure a webhook per repo/project |
| Latency | Up to one poll interval | Instant |
| Missed events | Self-healing: next poll sees the PR anyway | A dropped delivery is gone unless you also poll as a backup |
| Dedup | Needed (state file, included here) | Still needed (Bitbucket retries deliveries) |

For "tell people about their new PRs", a few minutes of latency is fine, and
polling removes every infrastructure conversation. If you later want instant
notifications, add a small HTTP listener for Bitbucket's webhook events and
keep this poller as the safety net — the state/dedup, matching, and messaging
modules all stay the same. (Also worth knowing: Zulip has a *built-in*
Bitbucket webhook integration, but it only posts to a stream — it can't DM the
right people, which is the point of this bot.)

## Quick demo — no credentials needed

```bash
cp .env.example .env          # already set up for demo mode
docker compose --profile demo up --build
```

Watch the bot's logs. First cycle:

```
first run: recorded 2 already-open pull request(s) without notifying ...
cycle done: 2 open PR(s), 2 new, 0 DM(s) sent
```

That's the **first-run seeding**: PRs that were already open when the bot
first starts are recorded but not announced, so nobody gets blasted with the
backlog. Now "open" a new PR in another terminal:

```bash
docker compose exec mock-bitbucket python add_pr.py --title "Ship the demo"
```

Within one poll interval (30 s in demo config) you'll see:

```
[DRY RUN] would post to #engineering > PRs / DEMO/backend: **Dana Developer** opened [DEMO/backend #3: Ship the demo](...)
[DRY RUN] would DM Alex Reviewer: **Dana Developer** opened [DEMO/backend #3: Ship the demo](...) and asked for your review.
WARNING ... no Zulip user is named 'Jordan External' - add a user map entry ...
```

"Jordan External" is included on purpose — that's what an unmatched Bitbucket
user looks like. Fix it by adding to `.env`:

```
USER_MAP_JSON={"jordan external": "alex@example.com"}
```

and restarting (`docker compose --profile demo up -d`); Jordan's pending DM
goes out on the next poll. Other things to try:

- Restart the bot (`docker compose restart bot`) — note **nothing is re-sent**
  (state lives in the `state` volume).
- Reset the demo completely: `docker compose --profile demo down -v`.

## Going real

1. **Zulip**: in your org, *Settings → Personal → Bots → Add a new bot*
   (type: Generic). Put its email + API key + your site URL in `.env`, and set
   `DRY_RUN=false`. (Tip: keep `DRY_RUN=true` with real credentials first —
   it fetches the real user directory and logs exactly who *would* get DMed.)
2. **Bitbucket**: set `BITBUCKET_BASE_URL` to your server, add credentials
   (see below), and set `BITBUCKET_PROJECTS`/`BITBUCKET_REPOS` to what to
   watch. Set `POLL_INTERVAL_SECONDS=300`.
3. Run without the mock: `docker compose up -d --build`.

### Bitbucket auth cheat sheet

| Setup | BITBUCKET_FLAVOR | Credentials |
|---|---|---|
| Self-hosted Server / Data Center | `server` | `BITBUCKET_TOKEN` = a [personal access token](https://confluence.atlassian.com/bitbucketserver/personal-access-tokens-939515499.html) (sent as Bearer), or username + token via basic auth |
| bitbucket.org | `cloud` | `BITBUCKET_USERNAME` + `BITBUCKET_TOKEN` = app password, or a workspace access token alone |

Rule: if `BITBUCKET_USERNAME` is set, basic auth is used; otherwise the token
is sent as a `Bearer` header.

## How it works

```
every POLL_INTERVAL_SECONDS:
  fetch all open PRs (repos listed explicitly + discovered from projects)
  fetch the Zulip user directory
  for each PR not fully handled yet:
    stream announcement (once per PR, if ZULIP_STREAM is set)
    DM each reviewer we can match to a Zulip user (once per person per PR)
  persist state (/data/state.json, atomic write)
```

Dedup details, all in [bot/state.py](bot/state.py):

- **Per-recipient**: state stores *who was notified about which PR*, so a
  failed DM is retried next cycle without re-DMing people who already got it,
  and (with `NOTIFY_NEW_REVIEWERS=true`) reviewers added to an existing PR
  still get pinged.
- **First-run seeding**: with an empty state file, existing PRs are recorded
  silently (see demo above). Also the failure mode after state corruption —
  worst case is missed notifications, never a spam storm.
- **Age-based pruning**: PRs not seen open for `PRUNE_DAYS` are forgotten.
  Age-based (not "absent from last poll") so a temporarily unreachable repo
  doesn't trigger re-notification when it comes back.
- A cycle in which some repos failed to fetch never seeds or prunes.

Name matching ([bot/matching.py](bot/matching.py)): explicit
`USER_MAP_JSON`/`USER_MAP_FILE` overrides win (keys = Bitbucket username *or*
display name, values = Zulip email); otherwise a case-insensitive unique
full-name match. Ambiguous or unknown names are skipped with a warning, never
guessed. Bots and deactivated accounts never match.

## Configuration reference

| Variable | Default | Meaning |
|---|---|---|
| `ZULIP_SITE` / `ZULIP_EMAIL` / `ZULIP_API_KEY` | — | Bot credentials (required unless `DRY_RUN=true`) |
| `ZULIP_STREAM` | empty | Stream to announce new PRs in; empty disables |
| `ZULIP_TOPIC` | `PRs / {repo}` | Topic template, `{repo}` substituted |
| `BITBUCKET_FLAVOR` | `server` | `server` or `cloud` |
| `BITBUCKET_BASE_URL` | — | e.g. `https://bitbucket.yourcompany.com`; for cloud defaults to the public API |
| `BITBUCKET_USERNAME` / `BITBUCKET_TOKEN` | empty | See auth cheat sheet |
| `BITBUCKET_PROJECTS` | — | Comma-separated project keys (server) / workspace (cloud); every repo inside is polled |
| `BITBUCKET_REPOS` | — | Comma-separated `PROJECT/slug` for specific repos (can combine with the above) |
| `POLL_INTERVAL_SECONDS` | `300` | Poll cadence |
| `DRY_RUN` | `false` | Log instead of send |
| `NOTIFY_ON_FIRST_RUN` | `false` | `true` = announce the whole backlog on first start |
| `NOTIFY_NEW_REVIEWERS` | `true` | DM reviewers added after PR creation; also retries failed sends |
| `PRUNE_DAYS` | `30` | Forget PRs not seen open this long |
| `USER_MAP_JSON` / `USER_MAP_FILE` | empty | Manual Bitbucket→Zulip mapping |
| `STATE_FILE` | `/data/state.json` | Dedup state path (volume-backed) |
| `LOG_LEVEL` | `INFO` | Logging verbosity |

## Tests

Unit tests cover the two fiddly parts — dedup state and name matching:

```bash
docker compose --profile test run --rm tests
```

## Fitting this into the work repo

The notifier is a **separate long-running process** from your existing
interactive LLM bot — run it as a second service in the same compose file,
sharing the same env. The pieces most worth lifting as-is:
[bot/state.py](bot/state.py) (dedup), [bot/matching.py](bot/matching.py)
(name→user resolution — your LLM bot could reuse this for "my open PRs"), and
[bot/bitbucket.py](bot/bitbucket.py) (normalized Server/Cloud clients).
