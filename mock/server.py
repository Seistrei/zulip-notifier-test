"""A tiny stand-in for the Bitbucket Server REST API, driven by a JSON file.

Implements just enough for the notifier:
    GET /rest/api/1.0/projects/{KEY}/repos
    GET /rest/api/1.0/projects/{KEY}/repos/{slug}/pull-requests?state=OPEN

The data file is re-read on every request, so editing it (by hand or with
add_pr.py) takes effect on the bot's next poll. Standard library only.
"""
import json
import logging
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DATA_FILE = os.environ.get("MOCK_DATA_FILE", "/data/pull_requests.json")
REPOS_RE = re.compile(r"^/rest/api/1\.0/projects/([^/]+)/repos/?$")
PRS_RE = re.compile(r"^/rest/api/1\.0/projects/([^/]+)/repos/([^/]+)/pull-requests/?$")

log = logging.getLogger("mock-bitbucket")


def load_data() -> dict:
    with open(DATA_FILE, encoding="utf-8") as fh:
        return json.load(fh)


def page_of(values: list) -> dict:
    return {"size": len(values), "limit": 100, "isLastPage": True, "start": 0, "values": values}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        try:
            data = load_data()
        except (OSError, json.JSONDecodeError) as exc:
            return self._send(500, {"errors": [{"message": f"mock data unreadable: {exc}"}]})

        if match := REPOS_RE.match(parsed.path):
            project = match.group(1)
            slugs = sorted({
                full.split("/", 1)[1]
                for full in data
                if full.split("/", 1)[0].casefold() == project.casefold()
            })
            return self._send(200, page_of(
                [{"slug": slug, "name": slug, "project": {"key": project}} for slug in slugs]
            ))

        if match := PRS_RE.match(parsed.path):
            query = parse_qs(parsed.query)
            wanted = (query.get("state", ["OPEN"])[0] or "OPEN").upper()
            repo_key = f"{match.group(1)}/{match.group(2)}"
            prs = next(
                (v for k, v in data.items() if k.casefold() == repo_key.casefold()), []
            )
            if wanted != "ALL":
                prs = [pr for pr in prs if pr.get("state", "OPEN").upper() == wanted]
            return self._send(200, page_of(prs))

        self._send(404, {"errors": [{"message": f"mock has no route for {parsed.path}"}]})

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        log.info(fmt, *args)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    log.info("mock Bitbucket Server listening on :7990 (data: %s)", DATA_FILE)
    ThreadingHTTPServer(("0.0.0.0", 7990), Handler).serve_forever()


if __name__ == "__main__":
    main()
