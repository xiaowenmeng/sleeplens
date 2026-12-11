"""What each answer cost, at the price of the service that bills it."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from sleeplens.config import Settings
from sleeplens.dashboard import DashboardSession
from sleeplens.pricing import cost_cny, is_peak

EVENING = datetime(2026, 12, 11, 17, tzinfo=timezone.utc)  # Friday, 01:00 on Saturday in China.
MORNING = datetime(2026, 12, 11, 2, tzinfo=timezone.utc)  # Friday, 10:00 in China.
OFFICIAL, ANYWHERE = "https://api.deepseek.com", "https://api.chatanywhere.tech/v1"


def used(sent=1_000_000, written=1_000_000, **extra):
    return SimpleNamespace(prompt_tokens=sent, completion_tokens=written, total_tokens=sent + written, **extra)


@pytest.mark.parametrize("url,model,usage,expected", [
    (OFFICIAL, "deepseek-flash", used(), 5), (OFFICIAL, "deepseek-v4-flash", used(), 5),
    (OFFICIAL, "deepseek-flash", used(prompt_cache_hit_tokens=500_000), 4.51),
    (ANYWHERE, "deepseek-v4.1-flash", used(prompt_tokens_details=SimpleNamespace(cached_tokens=1_000_000)), 3.216),
    (ANYWHERE, "deepseek-v4-flash", used(), 4.8),
    (ANYWHERE, "deepseek-v4-flash", used(prompt_cache_hit_tokens=1_000_000), 4.8),  # No cached price is published.
    (ANYWHERE, "something-else", used(), None), (OFFICIAL, "deepseek-flash", None, None),
])
def test_price_follows_the_service_and_model(url, model, usage, expected):
    settings = Settings(api_key="x", model=model, base_url=url)
    assert cost_cny(settings, usage, EVENING) == (None if expected is None else pytest.approx(expected))
    if expected:
        assert cost_cny(settings, usage, MORNING) == pytest.approx(expected * 2)


@pytest.mark.parametrize("hour,peak", [(0, False), (1, True), (3, True), (4, False), (6, True), (9, True), (10, False)])
def test_peak_hours_in_china(hour, peak):
    assert is_peak(datetime(2026, 12, 11, hour, tzinfo=timezone.utc)) is peak
    assert not is_peak(datetime(2026, 12, 12, hour, tzinfo=timezone.utc))  # Saturday


def test_an_unknown_service_has_no_price():
    assert cost_cny(None, used(), EVENING) is None


def test_the_cost_of_every_request_is_kept_with_the_answer(tmp_path):
    class Client:
        def complete(self, messages, tools, timeout):
            message = SimpleNamespace(role="assistant", content="Not usable.", tool_calls=None, model_dump=lambda **_: {"role": "assistant", "content": "Not usable."})
            return SimpleNamespace(model="m", usage=used(10_000, 100), choices=[SimpleNamespace(message=message, finish_reason="stop")])

        def close(self):
            pass
    settings = Settings(api_key="x", model="deepseek-v4-flash", base_url=ANYWHERE)
    session = DashboardSession(model_factory=lambda: (Client(), settings), trace_folder=tmp_path)
    calls = session.send("How long did P03 sleep last night?")["model_calls"]
    assert calls and all(call["cost_cny"] in (pytest.approx(.01236), pytest.approx(.02472)) for call in calls)
