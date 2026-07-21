"""Message composition (Zulip Markdown)."""
from bot.models import PullRequest

MAX_TOPIC_LENGTH = 60  # Zulip's topic limit


def review_dm(pr: PullRequest) -> str:
    return (
        f"**{pr.author.display_name}** opened [{pr.repo} #{pr.id}: {pr.title}]({pr.url}) "
        f"and asked for your review."
    )


def stream_announcement(pr: PullRequest) -> str:
    lines = [f"**{pr.author.display_name}** opened [{pr.repo} #{pr.id}: {pr.title}]({pr.url})"]
    if pr.reviewers:
        lines.append("Reviewers: " + ", ".join(r.display_name for r in pr.reviewers))
    return "\n".join(lines)


def stream_topic(template: str, pr: PullRequest) -> str:
    try:
        topic = template.format(repo=pr.repo) or pr.repo
    except (KeyError, IndexError, ValueError):
        topic = pr.repo
    return topic[:MAX_TOPIC_LENGTH]
