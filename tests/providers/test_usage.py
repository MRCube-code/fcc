import json

from providers.common import usage
from providers.common.usage import Limit, UsageTracker


def test_counts_requests_tokens_and_errors():
    tracker = UsageTracker()
    tracker.record("groq/openai/gpt-oss-20b", 100, 20)
    tracker.record("groq/openai/gpt-oss-20b", 50, 5)
    tracker.record("groq/openai/gpt-oss-20b", failed=True)
    row = tracker.snapshot({})["models"]["groq/openai/gpt-oss-20b"]
    assert row["requests"] == 2
    assert row["errors"] == 1
    assert row["tokens"] == 175


def test_left_is_shown_only_where_a_limit_is_known():
    tracker = UsageTracker()
    tracker.record("groq/a", 6000, 500)
    tracker.record("gemini/b", 10, 10)
    limits = {"groq": Limit(requests_per_day=1000, tokens_per_minute=8000)}
    snap = tracker.snapshot(limits)["models"]
    assert snap["groq/a"]["requests_left"] == 999
    assert snap["groq/a"]["tokens_per_minute_left"] == 1500
    assert "requests_left" not in snap["gemini/b"]


def test_account_wide_limit_adds_up_all_models_of_the_provider():
    tracker = UsageTracker()
    tracker.record("openrouter/a:free", 1, 1)
    tracker.record("openrouter/b:free", 1, 1)
    limits = {"openrouter": Limit(requests_per_day=50, scope="account")}
    providers = tracker.snapshot(limits)["providers"]
    assert providers["openrouter"]["requests_left"] == 48


def test_tokens_per_minute_window_expires(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(usage.time, "monotonic", lambda: now[0])
    tracker = UsageTracker()
    tracker.record("groq/a", 700, 300)
    limits = {"groq": Limit(tokens_per_minute=8000)}
    assert tracker.snapshot(limits)["models"]["groq/a"]["tokens_last_minute"] == 1000
    now[0] += 61
    assert tracker.snapshot(limits)["models"]["groq/a"]["tokens_last_minute"] == 0


def test_counts_survive_a_restart_but_not_a_new_day(tmp_path):
    path = tmp_path / "usage.json"
    first = UsageTracker()
    first.attach(path)
    first.record("groq/a", 10, 5)

    second = UsageTracker()
    second.attach(path)
    assert second.snapshot({})["models"]["groq/a"]["requests"] == 1

    stale = json.loads(path.read_text())
    stale["day"] = "2000-01-01"
    path.write_text(json.dumps(stale))
    third = UsageTracker()
    third.attach(path)
    assert third.snapshot({})["models"] == {}


def test_unreadable_file_is_ignored(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text("not json")
    tracker = UsageTracker()
    tracker.attach(path)
    assert tracker.snapshot({})["models"] == {}


def test_saves_are_batched_and_flush_writes_the_rest(tmp_path, monkeypatch):
    path = tmp_path / "usage.json"
    tracker = UsageTracker()
    tracker.attach(path)
    tracker.record("groq/a", 1, 1)  # first one is written at once
    writes = []
    real = tracker.flush
    monkeypatch.setattr(tracker, "flush", lambda: (writes.append(1), real())[1])
    for _ in range(50):
        tracker.record("groq/a", 1, 1)
    assert writes == []  # inside the interval: no disk write per request
    assert json.loads(path.read_text())["models"]["groq/a"]["requests"] == 1
    tracker.flush()
    assert json.loads(path.read_text())["models"]["groq/a"]["requests"] == 51


def test_flush_is_atomic_and_leaves_no_temp_file(tmp_path):
    path = tmp_path / "usage.json"
    tracker = UsageTracker()
    tracker.attach(path)
    tracker.record("groq/a", 1, 1)
    tracker.record("groq/a", 1, 1)
    tracker.flush()
    assert [p.name for p in tmp_path.iterdir()] == ["usage.json"]


def test_flush_without_a_file_or_changes_does_nothing(tmp_path):
    UsageTracker().flush()
    tracker = UsageTracker()
    tracker.attach(tmp_path / "u.json")
    tracker.flush()
    assert not (tmp_path / "u.json").exists()
