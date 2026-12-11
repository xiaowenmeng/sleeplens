"""Sleep records a visitor fills in themselves, kept apart from the demo profiles.

Each browser session owns one OwnRecords object. It is made visible to the
analysis tools only inside ``using(...)``, so one visitor can never read
another's entries. Nothing here writes to the server's disk.
"""

import csv
import io
import json
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sleeplens.data import (
    OWN_PROFILE_ID, STAGE_FIELDS, DataQualityError, SleepProfile, SleepRecord, parse_iso_date, validate_details,
)


BERLIN = ZoneInfo("Europe/Berlin")
MAX_NIGHTS = 400
MAX_HOURS = 16  # Longer than this is far more often a mixed-up am/pm than a real night.
MAX_FILE_BYTES = 200_000
AGES = (18, 100)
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
    """
    if not isinstance(day, date) or not isinstance(fell_asleep, time) or not isinstance(woke_up, time):
        raise EntryError("missing_times")
    if day > today:
        raise EntryError("future_date")
    if type(awakenings) is not int or type(awake_min) is not int or awakenings < 0 or awake_min < 0:
        raise EntryError("bad_number")
    start_day = day if fell_asleep < woke_up else day - timedelta(days=1)
    onset, wake = _local(start_day, fell_asleep), _local(day, woke_up)
    elapsed = int((wake.astimezone(timezone.utc) - onset.astimezone(timezone.utc)).total_seconds() // 60)
    if not 0 < elapsed <= MAX_HOURS * 60:
        raise EntryError("too_long")
    if (awakenings == 0) != (awake_min == 0) or awakenings > awake_min:
        raise EntryError("awakenings_mismatch")
    slept = elapsed - awake_min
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
        self.age = None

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
        self.age = None

    def set_age(self, age):
        if age is not None and (type(age) is not int or not AGES[0] <= age <= AGES[1]):
            raise EntryError("bad_age")
        self.age = age

    # --- files -------------------------------------------------------------
    def _rows(self):
        for record in self.records:
            values = form_values(record)
            yield [values["day"].isoformat(), f"{values['fell_asleep']:%H:%M}", f"{values['woke_up']:%H:%M}", values["awakenings"], values["awake_min"],
                   "" if values["deep_min"] is None else values["deep_min"], "" if values["rem_min"] is None else values["rem_min"]]

    def to_csv(self):
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(COLUMNS)
        writer.writerows(self._rows())
        return output.getvalue()

    def import_csv(self, content, *, today):
        """Add every readable row. Returns (nights saved, [(line, problem code)])."""
        if len(content) > MAX_FILE_BYTES:
            raise EntryError("file_too_large")
        try:
            reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
            names = [(name or "").strip().lower() for name in reader.fieldnames or ()]
            if not set(COLUMNS[:3]) <= set(names):
                raise EntryError("file_columns")
            reader.fieldnames = names
            rows = list(reader)
        except (UnicodeDecodeError, csv.Error):
            raise EntryError("file_unreadable") from None
        saved, problems = set(), []
        for line, row in enumerate(rows, 2):
            if not any(isinstance(value, str) and value.strip() for value in row.values()):
                continue
            try:
                record = _read_row(row, today)
                self.save(record)
                saved.add(record.record_date)
            except EntryError as exc:
                problems.append((line, exc.code))
        return len(saved), problems

    def to_json(self):
        """The copy kept in the visitor's own browser."""
        return json.dumps({"version": 1, "age": self.age, "nights": list(self._rows())}, separators=(",", ":"))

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
        try:
            if self.age is None:
                self.set_age(data.get("age"))
        except EntryError:
            pass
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
    return build_record(day, clock("fell_asleep"), clock("woke_up"), number("awakenings", 0), number("awake_min", 0),
                        number("deep_min", None), number("rem_min", None), today=today)


# --- what the analysis tools can see ---------------------------------------
_ACTIVE = ContextVar("sleeplens_own_records", default=None)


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


def with_own_records(dataset):
    """The demo dataset plus the current visitor's own nights."""
    own = _ACTIVE.get()
    records = own.records if own is not None else ()
    return replace(dataset, records=dataset.records + records,
                   profiles=dataset.profiles + (SleepProfile(OWN_PROFILE_ID, own.age if own is not None else None),))
