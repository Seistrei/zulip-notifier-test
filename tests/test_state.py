from datetime import datetime, timedelta, timezone

from bot.state import State

NOW = datetime(2026, 7, 21, 12, 0, tzinfo=timezone.utc)


def make_state(tmp_path):
    return State.load(str(tmp_path / "state.json"))


def test_missing_file_means_first_run(tmp_path):
    state = make_state(tmp_path)
    assert not state.initialized
    assert not state.seen("DEMO/backend#1")


def test_touch_records_pr(tmp_path):
    state = make_state(tmp_path)
    state.touch("DEMO/backend#1", NOW)
    assert state.seen("DEMO/backend#1")


def test_mark_notified_is_per_recipient_and_idempotent(tmp_path):
    state = make_state(tmp_path)
    state.touch("DEMO/backend#1", NOW)
    state.mark_notified("DEMO/backend#1", "user:1002")
    state.mark_notified("DEMO/backend#1", "user:1002")
    state.mark_notified("DEMO/backend#1", "stream")
    assert state.notified("DEMO/backend#1") == {"user:1002", "stream"}


def test_roundtrip(tmp_path):
    path = str(tmp_path / "state.json")
    state = State.load(path)
    state.touch("DEMO/backend#1", NOW)
    state.mark_notified("DEMO/backend#1", "user:1002")
    state.mark_initialized()
    state.save()

    reloaded = State.load(path)
    assert reloaded.initialized
    assert reloaded.seen("DEMO/backend#1")
    assert reloaded.notified("DEMO/backend#1") == {"user:1002"}


def test_prune_drops_only_stale_entries(tmp_path):
    state = make_state(tmp_path)
    state.touch("old#1", NOW - timedelta(days=40))
    state.touch("fresh#2", NOW - timedelta(days=2))
    assert state.prune(NOW, max_age_days=30) == 1
    assert not state.seen("old#1")
    assert state.seen("fresh#2")


def test_corrupt_file_is_backed_up_and_reset(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{not json", encoding="utf-8")
    state = State.load(str(path))
    # Falls back to first-run behavior, so seeding prevents a notification storm.
    assert not state.initialized
    assert (tmp_path / "state.json.corrupt").exists()
