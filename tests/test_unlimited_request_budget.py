"""Offline coverage for disabling the lifetime cap without resetting its ledger."""

import sqlite3

import pytest

from sleeplens.config import ConfigError, load_settings
from sleeplens.request_budget import BudgetError, RequestBudget


def test_unlimited_budget_accepts_requests_after_historical_cap(tmp_path):
    path = tmp_path / "usage.sqlite3"
    budget = RequestBudget(path, request_limit=0)
    with sqlite3.connect(path) as db:
        db.executemany("INSERT INTO requests VALUES (?, 1, 2, 0, 'completed')",
                       [(f"old-{i}",) for i in range(260)])

    reservation = budget.reserve()
    assert budget.finish(reservation, "completed")
    reopened = RequestBudget(path, request_limit=0)
    assert reopened.status() == {
        "reserved_requests": 261, "active_requests": 0, "request_limit": 0,
        "remaining_requests": None, "max_concurrent": 2,
    }
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM requests WHERE id LIKE 'old-%'").fetchone()[0] == 260


def test_unlimited_budget_still_enforces_shared_concurrency(tmp_path):
    path = tmp_path / "usage.sqlite3"
    first = RequestBudget(path, request_limit=0, max_concurrent=1)
    second = RequestBudget(path, request_limit=0, max_concurrent=1)
    reservation = first.reserve()
    with pytest.raises(BudgetError, match="concurrency"):
        second.reserve()
    assert first.finish(reservation, "error")
    next_reservation = second.reserve()
    assert second.finish(next_reservation, "completed")
    assert first.status()["reserved_requests"] == 2


def test_finite_cap_still_counts_finished_requests(tmp_path):
    path = tmp_path / "usage.sqlite3"
    budget = RequestBudget(path, request_limit=1)
    assert budget.finish(budget.reserve(), "error")
    with pytest.raises(BudgetError, match="request limit"):
        RequestBudget(path, request_limit=1).reserve()
    assert budget.status()["remaining_requests"] == 0


@pytest.mark.parametrize("limit", [0, 260])
def test_settings_accept_unlimited_and_finite_cap(monkeypatch, tmp_path, limit):
    monkeypatch.setenv("SLEEPLENS_REQUEST_LIMIT", str(limit))
    monkeypatch.setenv("SLEEPLENS_BUDGET_DB", ".state/usage.sqlite3")
    settings = load_settings(tmp_path / ".env")
    assert settings.request_limit == limit


def test_settings_reject_negative_cap(monkeypatch, tmp_path):
    monkeypatch.setenv("SLEEPLENS_REQUEST_LIMIT", "-1")
    with pytest.raises(ConfigError):
        load_settings(tmp_path / ".env")


@pytest.mark.parametrize("limit", [-1, True, None])
def test_budget_rejects_invalid_cap(tmp_path, limit):
    with pytest.raises(ValueError):
        RequestBudget(tmp_path / "usage.sqlite3", request_limit=limit)


def test_daily_budget_resets_at_berlin_midnight_without_resetting_total(tmp_path, monkeypatch):
    from datetime import datetime
    path = tmp_path / "daily.sqlite3"
    def clock(value):
        monkeypatch.setattr("sleeplens.request_budget.time.time", lambda: datetime.fromisoformat(value).timestamp())
    clock("2026-06-10T21:59:59+00:00")
    budget = RequestBudget(path, request_limit=2, daily_limit=1)
    budget.finish(budget.reserve(), "error")
    with pytest.raises(BudgetError, match="Daily"):
        RequestBudget(path, daily_limit=1).reserve()
    clock("2026-06-10T22:00:00+00:00")
    assert budget.status()["remaining_today"] == 1
    budget.finish(budget.reserve(), "completed")
    clock("2026-06-11T22:00:00+00:00")
    with pytest.raises(BudgetError, match="Shared"):
        budget.reserve()


def test_busy_wait_retries_without_charging_extra(tmp_path, monkeypatch):
    budget = RequestBudget(tmp_path / "busy.sqlite3", max_concurrent=1)
    first = budget.reserve()
    monkeypatch.setattr("sleeplens.request_budget.time.sleep", lambda _: budget.finish(first, "error"))
    budget.finish(budget.reserve(wait_seconds=1), "error")
    assert budget.status()["reserved_requests"] == 2
    budget.finish(budget.reserve(), "error")
    assert budget.status(diagnostics=True)["recent_failures"]
    budget.finish(budget.reserve(), "completed")
    assert not budget.status(diagnostics=True)["recent_failures"]


def test_shared_daily_limit_respects_configured_total(monkeypatch, tmp_path):
    monkeypatch.setenv("SLEEPLENS_SHARE_MODE", "1")
    monkeypatch.setenv("SLEEPLENS_REQUEST_LIMIT", "300")
    monkeypatch.delenv("SLEEPLENS_DAILY_REQUEST_LIMIT", raising=False)
    cfg = load_settings(tmp_path / ".env")
    assert (cfg.daily_limit, cfg.request_limit) == (500, 300)
    monkeypatch.setenv("SLEEPLENS_DAILY_REQUEST_LIMIT", "0")
    assert load_settings(tmp_path / ".env").daily_limit == 0
    monkeypatch.setenv("SLEEPLENS_DAILY_REQUEST_LIMIT", "-1")
    with pytest.raises(ConfigError):
        load_settings(tmp_path / ".env")


def test_shared_allows_500_calls_before_the_daily_cutoff(monkeypatch, tmp_path):
    import time
    monkeypatch.setenv("SLEEPLENS_SHARE_MODE", "1")
    for key in ("SLEEPLENS_REQUEST_LIMIT", "SLEEPLENS_DAILY_REQUEST_LIMIT", "SLEEPLENS_BUDGET_DB"):
        monkeypatch.delenv(key, raising=False)
    budget = RequestBudget.from_settings(load_settings(tmp_path / ".env"))
    now = time.time()
    monkeypatch.setattr("sleeplens.request_budget.time.time", lambda: now)
    with sqlite3.connect(budget.path) as db:
        db.executemany("INSERT INTO requests VALUES (?, ?, ?, 0, 'completed')",
                       [(str(i), now, now) for i in range(499)])
    budget.finish(budget.reserve(), "completed")
    with pytest.raises(BudgetError, match="Daily"):
        budget.reserve()
    now += 26 * 3600
    assert budget.status()["remaining_today"] == 500
    assert budget.finish(budget.reserve(), "completed")
