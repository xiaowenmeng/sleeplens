"""Sleep records a visitor fills in themselves, kept apart from the demo profiles.

Each browser session owns one OwnRecords object. It is made visible to the
analysis tools only inside ``using(...)``, so one visitor can never read
another's entries. Nothing here writes to the server's disk.
"""

import csv
import io
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sleeplens.data import (
    OWN_PROFILE_ID, PROFILE_IDS, STAGE_FIELDS, DataQualityError, SleepProfile, SleepRecord, parse_iso_date, validate_details,
)


BERLIN = ZoneInfo("Europe/Berlin")
MAX_NIGHTS = 400
MAX_HOURS = 16  # Longer than this is far more often a mixed-up am/pm than a real night.
MAX_FILE_BYTES = 200_000
AGES = (18, 100)
WEIGHTS = (30, 300)  # kg
ACTIVITY = ("none", "1-2", "3-4", "5+")  # Days of exercise in a usual week.
COLUMNS = ("date", "fell_asleep", "woke_up", "awakenings", "awake_min", "deep_min", "rem_min")


class EntryError(ValueError):
    """A problem with what was typed; ``code`` selects the message to show."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _local(day, clock):
    """A real Berlin time. 02:30 does not exist on the night clocks go forward."""
    value = datetime.combine(day, clock.replace(second=0, microsecond=0), BERLIN)
    if value.astimezone(timezone.utc).astimezone(BERLIN).replace(tzinfo=None) != value.replace(tzinfo=None):
        raise EntryError("clock_change")
    return value


def build_record(day, fell_asleep, woke_up, awakenings=0, awake_min=0, deep_min=None, rem_min=None, *, today):
    """One validated night from form values. ``day`` is the date of waking up.

    Total sleep and light sleep are worked out, so the parts always add up.
    None for ``awakenings`` or ``awake_min`` means it isn't known, which is not zero.
    """
    if not isinstance(day, date) or not isinstance(fell_asleep, time) or not isinstance(woke_up, time):
        raise EntryError("missing_times")
    if day > today:
        raise EntryError("future_date")
    if any(value is not None and (type(value) is not int or value < 0) for value in (awakenings, awake_min)):
        raise EntryError("bad_number")
    start_day = day if fell_asleep < woke_up else day - timedelta(days=1)
    onset, wake = _local(start_day, fell_asleep), _local(day, woke_up)
    elapsed = int((wake.astimezone(timezone.utc) - onset.astimezone(timezone.utc)).total_seconds() // 60)
    if not 0 < elapsed <= MAX_HOURS * 60:
        raise EntryError("too_long")
    if awakenings is not None and awake_min is not None and ((awakenings == 0) != (awake_min == 0) or awakenings > awake_min):
        raise EntryError("awakenings_mismatch")
    slept = elapsed - (awake_min or 0)
    if slept <= 0:
        raise EntryError("awake_too_long")
    stages = dict.fromkeys(STAGE_FIELDS)
    if (deep_min is None) != (rem_min is None):
        raise EntryError("stages_incomplete")
    if deep_min is not None:
        if type(deep_min) is not int or type(rem_min) is not int or deep_min < 0 or rem_min < 0:
            raise EntryError("bad_number")
        if deep_min + rem_min > slept:
            raise EntryError("stages_too_long")
        stages = {"deep_sleep_min": deep_min, "light_sleep_min": slept - deep_min - rem_min, "rem_sleep_min": rem_min}
    details = {"sleep_onset": onset.isoformat(), "wake_time": wake.isoformat(),
               "night_awakenings": awakenings, "awake_min": awake_min, **stages}
    try:
        validate_details(details, slept, True, day, stages_optional=True)
    except DataQualityError:
        raise EntryError("bad_number") from None
    return SleepRecord(OWN_PROFILE_ID, day, slept, True, **details)


def form_values(record):
    """What was typed for a saved night, for editing it or writing it to a file."""
    onset, wake = (datetime.fromisoformat(getattr(record, name)).time() for name in ("sleep_onset", "wake_time"))
    return {"day": record.record_date, "fell_asleep": onset, "woke_up": wake, "awakenings": record.night_awakenings,
            "awake_min": record.awake_min, "deep_min": record.deep_sleep_min, "rem_min": record.rem_sleep_min}


class OwnRecords:
    def __init__(self):
        self._nights = {}
        self.offers = {}  # pattern -> newest night it had covered when the visitor answered
        self.viewing = None  # The sample profile chosen on the page, so a refresh keeps it.
        self.age = self.weight_kg = self.activity = None

    @property
    def about(self):
        """What the visitor told us about themselves, without the blanks."""
        return {name: value for name in ("age", "weight_kg", "activity") if (value := getattr(self, name)) is not None}

    def __bool__(self):
        return bool(self._nights)

    def __len__(self):
        return len(self._nights)

    @property
    def records(self):
        return tuple(self._nights[day] for day in sorted(self._nights))

    @property
    def dates(self):
        return tuple(sorted(self._nights))

    def get(self, day):
        return self._nights.get(day)

    def save(self, record):
        if record.record_date not in self._nights and len(self._nights) >= MAX_NIGHTS:
            raise EntryError("too_many")
        self._nights[record.record_date] = record

    def delete(self, day):
        return self._nights.pop(day, None) is not None

    def clear(self):
        self._nights.clear()
        self.offers = {}
        self.age = self.weight_kg = self.activity = None

    def set_age(self, age):
        if age is not None and (type(age) is not int or not AGES[0] <= age <= AGES[1]):
            raise EntryError("bad_age")
        self.age = age

    def set_weight(self, weight_kg):
        if weight_kg is not None and (type(weight_kg) not in {int, float} or not WEIGHTS[0] <= weight_kg <= WEIGHTS[1]):
            raise EntryError("bad_weight")
        self.weight_kg = None if weight_kg is None else round(float(weight_kg), 1)

    def set_activity(self, activity):
        if activity is not None and activity not in ACTIVITY:
            raise EntryError("bad_activity")
        self.activity = activity

    def add_all(self, records):
        """Save imported nights, newest first. Returns how many older ones didn't fit."""
        left_out = 0
        for record in sorted(records, key=lambda item: item.record_date, reverse=True):
            try:
                self.save(record)
            except EntryError:
                left_out += 1
        return left_out

    # --- files -------------------------------------------------------------
    def _rows(self):
        for record in self.records:
            values = form_values(record)
            yield [values["day"].isoformat(), f"{values['fell_asleep']:%H:%M}", f"{values['woke_up']:%H:%M}", *(
                "" if values[name] is None else values[name] for name in COLUMNS[3:])]

    def to_csv(self):
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(COLUMNS)
        writer.writerows(self._rows())
        return output.getvalue()

    def to_json(self):
        """The copy kept in the visitor's own browser."""
        return json.dumps({"version": 1, **self.about, **({"offers": self.offers} if self.offers else {}), **({"viewing": self.viewing} if self.viewing else {}), "nights": list(self._rows())}, separators=(",", ":"))

    def restore(self, text, *, today):
        """Load a browser copy; unreadable or outdated entries are left out."""
        try:
            data = json.loads(text) if isinstance(text, str) and len(text) <= MAX_FILE_BYTES else None
        except (ValueError, RecursionError):
            return 0
        nights = data.get("nights") if isinstance(data, dict) and data.get("version") == 1 else None
        if not isinstance(nights, list):
            return 0
        for values in nights[:MAX_NIGHTS]:
            if not isinstance(values, list) or len(values) != len(COLUMNS):
                continue
            try:
                record = _read_row(dict(zip(COLUMNS, map(str, values))), today)
                if record.record_date not in self._nights:  # Newer entries on the page win.
                    self.save(record)
            except EntryError:
                continue
        for name, setter in (("age", self.set_age), ("weight_kg", self.set_weight), ("activity", self.set_activity)):
            try:
                if getattr(self, name) is None:
                    setter(data.get(name))
            except (EntryError, TypeError):
                continue
        if data.get("viewing") in PROFILE_IDS:
            self.viewing = data["viewing"]
        offers = data.get("offers")
        if isinstance(offers, dict) and not self.offers:
            self.offers = {key: day for key, day in list(offers.items())[:20] if isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)}
        return len(self)


def _read_row(row, today):
    def text(name):
        value = row.get(name)
        return value.strip() if isinstance(value, str) else ""

    def number(name, default):
        if not text(name):
            return default
        if not (text(name).isascii() and text(name).isdigit()) or len(text(name)) > 4:
            raise EntryError("bad_number")
        return int(text(name))

    def clock(name):
        try:
            return datetime.strptime(text(name), "%H:%M").time()
        except ValueError:
            raise EntryError("missing_times") from None
    try:
        day = parse_iso_date(text("date"))
    except ValueError:
        raise EntryError("bad_date") from None
    return build_record(day, clock("fell_asleep"), clock("woke_up"), number("awakenings", None), number("awake_min", None),
                        number("deep_min", None), number("rem_min", None), today=today)


# --- what the analysis tools can see ---------------------------------------
_ACTIVE = ContextVar("sleeplens_own_records", default=None)
_SPEAKER = ContextVar("sleeplens_speaker", default=None)


@contextmanager
def using(own):
    """Make one visitor's records readable for the duration of one request."""
    token = _ACTIVE.set(own)
    try:
        yield own
    finally:
        _ACTIVE.reset(token)


def active():
    """The current visitor's records, or None when they have not entered any."""
    return _ACTIVE.get() or None


@contextmanager
def speaking_as(profile):
    """Whose nights "I" and "my" mean for one question: the profile chosen on the page."""
    token = _SPEAKER.set(profile)
    try:
        yield
    finally:
        _SPEAKER.reset(token)


def speaker():
    """The profile "I" means, or None when nothing was chosen."""
    return _SPEAKER.get() or (OWN_PROFILE_ID if active() else None)


def about_visitor():
    """Age, weight and activity the visitor filled in; needs no saved nights."""
    own = _ACTIVE.get()
    return own.about if own is not None else {}


def with_own_records(dataset):
    """The demo dataset plus the current visitor's own nights."""
    own = _ACTIVE.get()
    records = own.records if own is not None else ()
    return replace(dataset, records=dataset.records + records,
                   profiles=dataset.profiles + (SleepProfile(OWN_PROFILE_ID, own.age if own is not None else None),))
