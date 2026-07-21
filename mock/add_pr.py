"""Append a fake open pull request to the mock's data file.

Run it inside the running container:

    docker compose exec mock-bitbucket python add_pr.py --title "Try me"

The default reviewers include "Jordan External", who has no matching Zulip
user, so you also get to see the unmatched-name warning and can try fixing it
with USER_MAP_JSON.
"""
import argparse
import json
import os
import time

DATA_FILE = os.environ.get("MOCK_DATA_FILE", "/data/pull_requests.json")


def username_for(display_name: str) -> str:
    parts = display_name.split()
    return (parts[0][:1] + parts[-1]).lower() if parts else "user"


def as_user(display_name: str) -> dict:
    return {"user": {"name": username_for(display_name), "displayName": display_name}}


def main():
    parser = argparse.ArgumentParser(description="add a mock pull request")
    parser.add_argument("--repo", default="DEMO/backend", help="PROJECT/slug key in the data file")
    parser.add_argument("--title", default=None)
    parser.add_argument("--author", default="Dana Developer")
    parser.add_argument(
        "--reviewers",
        default="Alex Reviewer,Jordan External",
        help="comma-separated display names",
    )
    args = parser.parse_args()

    with open(DATA_FILE, encoding="utf-8") as fh:
        data = json.load(fh)

    next_id = 1 + max((pr["id"] for prs in data.values() for pr in prs), default=0)
    project, slug = args.repo.split("/", 1)
    title = args.title or f"Demo change #{next_id}"
    reviewers = [name.strip() for name in args.reviewers.split(",") if name.strip()]

    data.setdefault(args.repo, []).append({
        "id": next_id,
        "title": title,
        "state": "OPEN",
        "createdDate": int(time.time() * 1000),
        "author": as_user(args.author),
        "reviewers": [as_user(name) for name in reviewers],
        "links": {"self": [{
            "href": f"http://localhost:7990/projects/{project}/repos/{slug}/pull-requests/{next_id}"
        }]},
    })

    with open(DATA_FILE, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)

    print(f"Opened mock PR {args.repo} #{next_id}: {title!r} (reviewers: {', '.join(reviewers) or 'none'})")
    print("The bot will pick it up on its next poll.")


if __name__ == "__main__":
    main()
