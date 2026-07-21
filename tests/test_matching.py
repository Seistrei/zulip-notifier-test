from bot.matching import UserMatcher
from bot.models import BitbucketUser


def member(user_id, name, email, **kw):
    return {
        "user_id": user_id,
        "full_name": name,
        "email": email,
        "is_bot": kw.get("is_bot", False),
        "is_active": kw.get("is_active", True),
    }


MEMBERS = [
    member(1, "Alex Reviewer", "alex@example.com"),
    member(2, "Riley Reviewer", "riley@example.com"),
    member(3, "Taylor Dupe", "taylor1@example.com"),
    member(4, "Taylor Dupe", "taylor2@example.com"),
    member(5, "Robo Helper", "robo@example.com", is_bot=True),
    member(6, "Gone Person", "gone@example.com", is_active=False),
]


def test_matches_display_name_case_and_whitespace_insensitively():
    matcher = UserMatcher(MEMBERS, {})
    got = matcher.resolve(BitbucketUser("alex   REVIEWER", "areviewer"))
    assert got and got["user_id"] == 1


def test_unknown_name_returns_none():
    assert UserMatcher(MEMBERS, {}).resolve(BitbucketUser("Nobody Here", "nb")) is None


def test_ambiguous_name_returns_none():
    assert UserMatcher(MEMBERS, {}).resolve(BitbucketUser("Taylor Dupe", "tdupe")) is None


def test_override_by_username_disambiguates():
    matcher = UserMatcher(MEMBERS, {"tdupe": "taylor2@example.com"})
    got = matcher.resolve(BitbucketUser("Taylor Dupe", "tdupe"))
    assert got and got["user_id"] == 4


def test_override_by_display_name():
    matcher = UserMatcher(MEMBERS, {"jordan external": "alex@example.com"})
    got = matcher.resolve(BitbucketUser("Jordan External", ""))
    assert got and got["user_id"] == 1


def test_override_to_unknown_email_returns_none():
    matcher = UserMatcher(MEMBERS, {"tdupe": "not-a-user@example.com"})
    assert matcher.resolve(BitbucketUser("Taylor Dupe", "tdupe")) is None


def test_bots_and_deactivated_users_never_match():
    matcher = UserMatcher(MEMBERS, {})
    assert matcher.resolve(BitbucketUser("Robo Helper", "")) is None
    assert matcher.resolve(BitbucketUser("Gone Person", "")) is None
