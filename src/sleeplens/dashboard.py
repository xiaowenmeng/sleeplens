"""Per-viewer dashboard state. Browsing never initializes an API client."""

import json
from datetime import timedelta
from pathlib import Path

from sleeplens.agent import ChatSession
from sleeplens.analysis import analyze_sleep, berlin_today, current_dataset
from sleeplens import coaching
from sleeplens.config import ConfigError, load_settings, load_share_settings
from sleeplens.data import parse_iso_date
from sleeplens.data import DETAIL_FIELDS, OWN_PROFILE_ID, DataQualityError
from sleeplens.llm import DeepSeekClient, ModelNotConfigured
from sleeplens.own_records import OwnRecords, using
from sleeplens.telemetry import redact, save_share_event, save_turn
from sleeplens.onboarding import default_query


USABLE = {"ok", "partial_data", "no_data"}


def create_model():
    settings = load_settings()
    if not settings.has_api_key:
        raise ConfigError("请在服务器本地配置API key；无需在浏览器中输入密钥。")
    return DeepSeekClient(settings), settings


class DashboardSession:
    def __init__(self, *, model_factory=None, trace_folder=None, own=None):
        self.own = own if own is not None else OwnRecords()
        self._model_factory = model_factory or create_model
        self._trace_folder = trace_folder
        self._client = self._agent = self._settings = None
        self.turns = []
        self.answered_offer = None  # (finding, how many turns came before the answer)
        self._offers = {}  # sample profile -> pattern -> newest night it covered
        self.selection = {}
        self.analysis = None
        self._select_default()

    def _select_default(self):
        initial = default_query()
        self.apply_selection(initial["profile_id"], initial["start_date"], initial["compare_previous"],
                             days=selection_days(initial))

    def reset_chat(self):
        if self._client is not None:
            self._client.close()
        self._client = self._agent = self._settings = None
        self.turns = []
        self.answered_offer = None

    def finding(self):
        """A change worth mentioning in the records on screen, or None."""
        return coaching.find(self._nights(), today=berlin_today())

    def _nights(self, profile=None):
        """One person's records: the named profile, or the one chosen on the page."""
        profile = profile or self.selection.get("profile_id")
        try:
            with using(self.own):
                return [r for r in current_dataset().records if r.profile_id == profile]
        except (DataQualityError, OSError):
            return []

    def offer(self):
        """The finding to raise now. An episode is raised once, whatever the answer was."""
        if self._agent is not None and self._agent.careful:
            return None
        found = self.finding()
        if not found:
            return None
        answered = self._answered()  # One stretch of nights is raised once, whichever pattern it shows first.
        covered = max(answered.values(), default=None) if found.tips else answered.get(found.key)
        return None if covered and found.start.isoformat() <= covered else found

    def _answered(self):
        profile = self.selection.get("profile_id")
        return self.own.offers if profile == OWN_PROFILE_ID else self._offers.setdefault(profile, {})

    def apply_selection(self, profile_id: str, start_date: str, compare_previous: bool, *, days=7):
        if days not in {1, 7, 14}:
            raise ValueError("Choose one, seven or fourteen days")
        if days != 7:
            compare_previous = False  # Only a week is compared with the preceding week.
        try:
            end_date = (parse_iso_date(start_date) + timedelta(days=days - 1)).isoformat()
        except (ValueError, TypeError, OverflowError):
            end_date = start_date
        query = dict(profile_id=profile_id, start_date=start_date, end_date=end_date, compare_previous=compare_previous)
        with using(self.own):
            result = analyze_sleep(**query)
        self.analysis = result
        if result["status"] in USABLE:
            if query != self.selection:
                self.reset_chat()
            self.selection = query
        return result

    def record_dates(self, profile=None):
        """First and last waking date on record for someone, or None."""
        days = [r.record_date for r in self._nights(profile)]
        return (min(days), max(days)) if days else None

    def switch_profile(self, profile_id):
        """Show and talk about someone else, starting a fresh conversation.

        Keeps the dates on screen if that person has records there; otherwise
        moves to the latest ones, so a switch never lands on an empty view.
        """
        self.own.viewing = profile_id if profile_id != OWN_PROFILE_ID else None
        days = selection_days(self.selection) if self.selection else 7
        dates, start = [r.record_date.isoformat() for r in self._nights(profile_id)], self.selection.get("start_date")
        if not start or (dates and not any(start <= day <= self.selection["end_date"] for day in dates)):
            today = berlin_today()
            latest = parse_iso_date(max(dates)) if dates else today
            end = today if (today - latest).days < days else latest
            start = (end - timedelta(days=days - 1)).isoformat()
        return self.apply_selection(profile_id, start, self.selection.get("compare_previous", False), days=days)

    def records_changed(self, day=None):
        """The visitor saved or deleted nights; show and answer from the new ones.

        A night outside the dates on screen moves the view to the week that
        includes it, which starts a fresh conversation like any new selection.
        """
        if self._agent is not None:
            self._agent.records_changed()
        mine = self.selection.get("profile_id") == OWN_PROFILE_ID
        if not self.own:
            if mine:
                self._select_default()
            return
        if mine and (day is None or self.selection["start_date"] <= day.isoformat() <= self.selection["end_date"]):
            current = self.selection
            self.apply_selection(OWN_PROFILE_ID, current["start_date"], current["compare_previous"], days=selection_days(current))
            return
        self.own.viewing = None
        today, day = berlin_today(), day or self.own.dates[-1]
        end = today if (today - day).days < 7 else day
        self.apply_selection(OWN_PROFILE_ID, (end - timedelta(days=6)).isoformat(), False, days=7)

    def send(self, question: str) -> dict:
        if self._agent is None:
            self._agent = ChatSession(self)
        offered = self.offer()
        self._agent.coach.look(self.finding(), offered=offered is not None,
                               nights=lambda profile: coaching.overview(self._nights(profile), berlin_today()))
        with using(self.own):
            result = self._agent.ask(question, selected_query=self.selection or None)
        if offered and self._agent.coach.settled:
            self._answered()[offered.key] = offered.end.isoformat()
            if self.answered_offer is None:
                self.answered_offer = (offered, len(self.turns))
        result["request_timeout_seconds"] = self._settings.timeout_seconds if self._settings else None
        secrets = (self._settings.api_key,) if self._settings else ()
        # Redact known credential echoes before anything reaches the browser.
        result = json.loads(redact(json.dumps(result, ensure_ascii=False), secrets))
        # The person and dates on the page stay as the visitor chose them. A question
        # about P02 or one night must not change what "I" means in the next one.
        try:
            sharing = load_share_settings()
            if sharing.enabled:
                path = save_share_event(result, folder=self._trace_folder, retention_days=sharing.log_days)
            else:
                path = save_turn(result, base_url=self._settings.base_url if self._settings else None,
                                 requested_model=self._settings.model if self._settings else None,
                                 secrets=secrets, folder=self._trace_folder)
            result["trace_filename"] = Path(path).name
        except OSError:
            result["trace_warning"] = "The model ran, but its local trace could not be saved."
        self.turns.append(result)
        if len(self.turns) > 12:
            self.turns = self.turns[-12:]
            if self.answered_offer:
                self.answered_offer = (self.answered_offer[0], self.answered_offer[1] - 1) if self.answered_offer[1] > 0 else None
        return result

    @property
    def settings(self):
        """The model service in use, or None before the first request."""
        return self._settings

    def complete(self, messages, tools, timeout):
        """Initialize the model only when the agent actually needs generation."""
        if self._client is None:
            try:
                self._client, self._settings = self._model_factory()
            except ConfigError:
                raise ModelNotConfigured("The sleep question service is unavailable: no API key is configured.") from None
        return self._client.complete(messages, tools, timeout=timeout)


def selection_days(selection: dict) -> int:
    """Number of waking dates a selection covers (1, 7 or 14)."""
    return (parse_iso_date(selection["end_date"]) - parse_iso_date(selection["start_date"])).days + 1


def chart_rows(analysis: dict) -> list[dict]:
    rows = []
    for scope in ("current", "previous"):
        segment = 0
        for night, record in enumerate(analysis.get("daily_records", {}).get(scope) or [], 1):
            if not record["sleep_valid"]:
                segment += 1
            rows.append({"period": scope, "night": night, "date": record["record_date"],
                         "minutes": record["sleep_min"], "valid": record["sleep_valid"],
                         "state": record["record_state"], "segment": f"{scope}-{segment}",
                         **{name: record.get(name) for name in DETAIL_FIELDS}})
    return rows
