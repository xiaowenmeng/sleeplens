"""Read sleep nights from a file exported by a watch or a health app.

Accepts tables (CSV, TSV, TXT), plain lines, JSON, and Apple Health XML, alone
or inside a ZIP. Columns are recognized by what they mean, not by one fixed
layout. Nothing is guessed: what a file doesn't say stays unknown, and a row
that can't be read is reported instead of repaired.
"""

import csv
import io
import json
import math
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from sleeplens.own_records import BERLIN, MAX_HOURS, EntryError, build_record

MAX_TEXT_BYTES = 20_000_000
MAX_XML_BYTES = 2_000_000_000  # Streamed, never held in memory.
MAX_ZIP_FILES = 400
MAX_ROWS = 20_000
FILE_TYPES = ("csv", "txt", "tsv", "json", "xml", "zip")

# Meaning -> accepted column names after _plain(); the first match wins.
_NAMES = {
    "date": ("date", "day", "record date", "date of sleep", "waking date", "wake date", "calendar date", "woke up on", "date you woke up", "sleep date", "night", "日期", "醒来日期", "醒来的日期", "睡眠日期", "datum"),
    "start": ("fell asleep", "fell asleep at", "asleep at", "sleep onset", "sleep start", "sleep start time", "onset", "start time", "start", "start date", "sleep start timestamp gmt", "sleep start timestamp local",
              "bedtime start", "bedtime", "bed time", "from", "睡着", "入睡", "入睡时间", "入睡时刻", "睡着时间", "几点睡着", "开始时间", "开始", "eingeschlafen"),
    "end": ("woke up", "woke up at", "wake up", "wake time", "wake up time", "wake onset", "sleep end", "sleep end time", "end time", "end", "end date", "sleep end timestamp gmt", "sleep end timestamp local",
            "bedtime end", "rise time", "until", "to", "醒来", "醒来时间", "醒来时刻", "几点醒来", "结束时间", "结束", "起床时间", "ende", "aufgewacht"),
    "asleep": ("minutes asleep", "asleep duration", "total sleep duration", "total sleep time", "total sleep", "time asleep", "sleep time", "sleep min", "sleep minutes", "minutes of sleep", "asleep", "sleep duration",
               "duration", "睡眠时长", "总睡眠", "总睡眠时长", "睡眠时间", "实际睡眠"),
    "awake": ("awake min", "minutes awake", "awake time", "awake minutes", "awake duration", "awake sleep", "time awake", "wake minutes", "levels summary wake minutes", "levels summary awake minutes", "awake",
              "清醒", "清醒时长", "清醒时间", "清醒分钟数", "夜里清醒"),
    "awakenings": ("awakenings", "number of awakenings", "night awakenings", "awake count", "awakenings count", "awakening count", "times awake", "times woken", "wake count", "levels summary wake count", "levels summary awake count", "夜醒次数", "夜醒", "醒来次数", "清醒次数"),
    "deep": ("deep min", "minutes deep sleep", "deep sleep duration", "deep sws duration", "deep sleep", "deep sleep min", "deep minutes", "deep", "levels summary deep minutes", "深睡", "深睡时长", "深度睡眠"),
    "rem": ("rem min", "minutes rem sleep", "rem sleep duration", "rem duration", "rem sleep", "rem sleep min", "rem minutes", "rem", "levels summary rem minutes", "快速眼动", "rem时长", "快速眼动睡眠"),
    "light": ("light min", "minutes light sleep", "light sleep duration", "light duration", "light sleep", "light sleep min", "light minutes", "light", "core sleep", "core", "levels summary light minutes", "浅睡", "浅睡时长", "浅度睡眠"),
    "main": ("main sleep", "is main sleep"),
    "nap": ("nap", "is nap"),
    "offset": ("time offset",),
}
_DURATIONS = ("asleep", "awake", "deep", "rem", "light")
_IN_BED = {"bedtime start", "bedtime", "bed time"}
_BLANK = {"", "-", "--", "–", "n/a", "na", "null", "none", "nan"}


@dataclass
class Found:
    """What a file contains, before anything is saved."""
    records: tuple = ()
    problems: tuple = ()  # (row number, problem code)
    notes: dict = field(default_factory=dict)  # note code -> how many nights
    kind: str = "table"


@dataclass
class _Night:
    row: int
    start: datetime  # Local wall-clock time where the person slept.
    end: datetime
    asleep: int | None = None
    awake: int | None = None
    awakenings: int | None = None
    deep: int | None = None
    rem: int | None = None
    light: int | None = None
    main: bool | None = None
    in_bed: bool = False


# --- small readers ---------------------------------------------------------

def _plain(name):
    """"minutesAsleep", "Deep (SWS) duration (min)", "com.x.sleep.start_time" -> plain words."""
    text = str(name or "").strip().lstrip("﻿")
    text = re.sub(r"^com\.samsung\.[\w.]*\.(?=\w+$)", "", text)
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text)
    text = re.sub(r"[(（](?:min(?:utes?|s)?|sec(?:onds?)?|s|h(?:ours?|rs?)?|hh:mm|分钟|分|小时)[)）]", " ", text, flags=re.I)
    return re.sub(r"[\W_]+", " ", text).strip().lower().removesuffix(" seconds").removesuffix(" in seconds")


_LOOKUP = {name: (meaning, order) for meaning, names in _NAMES.items() for order, name in enumerate(names)}


def _columns(names):
    """meaning -> the original column name."""
    best = {}
    for name in names:
        found = _LOOKUP.get(_plain(name))
        if found and (found[0] not in best or found[1] < best[found[0]][0]):
            best[found[0]] = (found[1], name)
    return {meaning: name for meaning, (_, name) in best.items()}


def _usable(columns):
    return "start" in columns and "end" in columns


_DATE = r"(?P<y>\d{4})[-/.年](?P<m>\d{1,2})[-/.月](?P<d>\d{1,2})日?|(?P<a>\d{1,2})(?P<sep>[-/.])(?P<b>\d{1,2})[-/.](?P<y2>\d{4}|\d{2})(?!\d)"
_CLOCK = r"(?P<h>\d{1,2})[:：](?P<min>\d{2})(?::\d{2}(?:\.\d+)?)?\s*(?P<ap>[ap]\.?m\.?)?"
_MOMENT = re.compile(rf"\s*(?:(?:{_DATE})(?:\s*[T ,]\s*|$))?\s*(?:{_CLOCK})?\s*(?P<zone>Z|GMT|UTC|[+-]\d{{2}}:?\d{{2}})?\s*", re.I)


def _day_first(values):
    """Whether 05/11/2026 means 5 November here; None if the file can't settle it."""
    pairs = [(int(m["a"]), int(m["b"]), m["sep"]) for value in values if (m := _MOMENT.fullmatch(str(value or ""))) and m["a"]]
    if any(sep == "." or a > 12 for a, _, sep in pairs):
        return True
    return False if any(b > 12 for _, b, _ in pairs) else None


def _moment(value, day_first, *, gmt=False):
    """(date or None, time or None) in local wall-clock time."""
    text = str(value if value is not None else "").strip()
    if re.fullmatch(r"\d{12,14}(?:\.0)?", text):  # Milliseconds since 1970.
        local = datetime.fromtimestamp(float(text) / 1000, timezone.utc).astimezone(BERLIN)
        return local.date(), local.time().replace(second=0, microsecond=0)
    match = _MOMENT.fullmatch(text)
    if not match or text.lower() in _BLANK:
        raise EntryError("bad_date" if re.match(r"\d{4}|\d+[/.]", text) else "missing_times")
    day = clock = None
    try:
        if match["y"]:
            day = date(int(match["y"]), int(match["m"]), int(match["d"]))
        elif match["a"]:
            if day_first is None:
                raise EntryError("ambiguous_date")
            a, b, year = int(match["a"]), int(match["b"]), int(match["y2"])
            day = date(year + (2000 if year < 100 else 0), *((b, a) if day_first else (a, b)))
        if match["h"]:
            hour = int(match["h"])
            if match["ap"]:
                if not 1 <= hour <= 12:
                    raise ValueError
                hour = hour % 12 + (12 if match["ap"].lower().startswith("p") else 0)
            clock = time(hour, int(match["min"]))
    except EntryError:
        raise
    except ValueError:
        raise EntryError("bad_date" if clock is None and not match["h"] else "missing_times") from None
    if day and not 2000 <= day.year < 2200:  # Exports write 0001-01-01 for "no date".
        raise EntryError("bad_date")
    if day and clock and (gmt or (match["zone"] or "").upper() in {"Z", "GMT", "UTC"}):
        local = datetime.combine(day, clock, timezone.utc).astimezone(BERLIN)
        day, clock = local.date(), local.time()
    return day, clock


def _minutes(value, seconds=False):
    """"450", "7h 30min", "7:30" or 27000 seconds -> minutes; None when blank."""
    text = str(value if value is not None else "").strip().lower()
    if text in _BLANK:
        return None
    if match := re.fullmatch(r"(?:(\d+)\s*(?:h|hr|hrs|hours?|小时|时))?\s*(?:(\d+)\s*(?:m|min|mins|minutes?|分钟|分))?\s*(?:(\d+)\s*(?:s|sec|seconds?|秒))?", text):
        if any(match.groups()):
            return int(match[1] or 0) * 60 + int(match[2] or 0) + (int(match[3] or 0) >= 30)
    if match := re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", text):
        return int(match[1]) * 60 + int(match[2])
    try:
        number = float(text.replace(",", "."))
    except ValueError:
        raise EntryError("bad_number") from None
    if not math.isfinite(number) or number < 0:
        raise EntryError("bad_number")
    return int(number / (60 if seconds else 1) + .5)


# --- rows with named values --------------------------------------------------

def _rows_to_nights(rows, columns, first_row, notes_kind):
    """Turn rows (dicts) into nights; returns (nights, problems)."""
    start_name, end_name = columns["start"], columns["end"]
    day_first = _day_first([row.get(columns[key]) for row in rows for key in ("date", "start", "end") if key in columns])
    gmt = {key: _plain(columns[key]).endswith(" gmt") for key in ("start", "end")}

    def in_seconds(key):
        if key not in columns:
            return False
        if re.search(r"second|\bsec\b", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", columns[key]), re.I):
            return True
        return bool(re.fullmatch(r"\d+(?:\.0)?", str(longest or "")) and float(longest) > 1440)
    # One unit for the file: 27000 can only be seconds, so its neighbors are too.
    numbers = [str(row.get(columns["asleep"])) for row in rows if "asleep" in columns and re.fullmatch(r"\d+(?:\.0)?", str(row.get(columns["asleep"])))]
    longest = max(numbers, key=float, default=None)
    seconds = {key: in_seconds(key) for key in _DURATIONS}
    nights, problems = [], []
    for number, row in enumerate(rows, first_row):
        if not any(str(value).strip() for value in row.values() if value is not None):
            continue
        try:
            named_day = _moment(row.get(columns["date"]), day_first)[0] if "date" in columns and str(row.get(columns["date"]) or "").strip() else None
            start_day, start = _moment(row.get(start_name), day_first, gmt=gmt["start"])
            end_day, end = _moment(row.get(end_name), day_first, gmt=gmt["end"])
            if start is None or end is None:
                raise EntryError("missing_times")
            end_day = end_day or (start_day + timedelta(days=start >= end) if start_day else named_day)
            if end_day is None:
                raise EntryError("bad_date")
            start_day = start_day or end_day - timedelta(days=start >= end)
            begins, ends = datetime.combine(start_day, start), datetime.combine(end_day, end)
            if "offset" in columns and (shift := re.fullmatch(r"UTC([+-])(\d{2}):?(\d{2})", str(row.get(columns["offset"]) or "").strip())):
                change = timedelta(hours=int(shift[2]), minutes=int(shift[3])) * (1 if shift[1] == "+" else -1)
                begins, ends = begins + change, ends + change
            values = {key: _minutes(row.get(columns[key]), seconds[key]) if key in columns else None for key in _DURATIONS}
            count = _minutes(row.get(columns["awakenings"])) if "awakenings" in columns else None
            flag = {key: {"true": True, "1": True, "yes": True, "false": False, "0": False, "no": False}.get(str(row.get(columns[key])).strip().lower()) if key in columns else None for key in ("main", "nap")}
            main = flag["main"] if flag["main"] is not None else None if flag["nap"] is None else not flag["nap"]
            nights.append(_Night(number, begins, ends, awakenings=count, main=main, in_bed=_plain(start_name) in _IN_BED, **values))
        except EntryError as exc:
            problems.append((number, exc.code))
        except OverflowError:
            problems.append((number, "bad_date"))
    return nights, problems


def _decode(content):
    if len(content) > MAX_TEXT_BYTES:
        raise EntryError("file_too_large")
    encodings = ("utf-16",) if content[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "gb18030", "cp1252")
    for encoding in encodings:
        try:
            text = content.decode(encoding)
        except UnicodeError:
            continue
        if "\x00" not in text:
            return text
    raise EntryError("file_unreadable")


def _read_table(text):
    """A table with a header row, whatever separates its columns."""
    lines = text.splitlines()
    for index, line in enumerate(lines[:15]):
        for separator in (",", ";", "\t", "|"):
            names = next(csv.reader([line], delimiter=separator), [])
            columns = _columns(names)
            if len(names) < 2 or not _usable(columns):
                continue
            body = "\n".join(lines[index + 1:])
            try:
                values = [row for row in csv.reader(io.StringIO(body), delimiter=separator)][:MAX_ROWS]
            except csv.Error:
                raise EntryError("file_unreadable") from None
            return _rows_to_nights([dict(zip(names, row)) for row in values], columns, index + 2, "table")
    return None


_LINE_DATE = re.compile(r"(?<!\d)(?:\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})(?!\d)")
_LINE_CLOCK = re.compile(r"(?<![\d:])\d{1,2}[:：]\d{2}(?::\d{2})?(?:\s*[ap]\.?m\.?)?(?![\d:])", re.I)
_LABELED = {"deep": r"deep(?: sleep)?|深睡", "rem": r"rem(?: sleep)?|快速眼动", "light": r"light(?: sleep)?|浅睡", "awake": r"awake|清醒", "awakenings": r"awakenings?|woke|夜醒|醒了"}


def _read_lines(text):
    """Plain notes, one night per line: "2026-12-10 23:15 07:05"."""
    rows, problems, dates = [], [], 0
    for number, line in enumerate(text.splitlines()[:MAX_ROWS], 1):
        days, clocks = _LINE_DATE.findall(line), None
        if not days:
            continue
        dates += 1
        rest = _LINE_DATE.sub(" ", line)
        clocks = _LINE_CLOCK.findall(rest)
        if len(clocks) != 2:
            problems.append((number, "missing_times"))
            continue
        rest = _LINE_CLOCK.sub(" ", rest)
        # With one date it is the waking date; with two, the night's start and end.
        row = {"row": number, "start": clocks[0], "end": clocks[1]}
        row.update({"date": days[0]} if len(days) == 1 else {"start": f"{days[0]} {clocks[0]}", "end": f"{days[1]} {clocks[1]}"})
        # "deep 60 rem 80" or "60 min deep, 80 min rem": whichever comes first sets the order.
        any_label = re.search("|".join(_LABELED.values()), rest, re.I)
        first_number = re.search(r"\d", rest)
        label_first = bool(any_label and first_number and any_label.start() < first_number.start())
        for key, words in _LABELED.items():
            pattern = (rf"(?:{words})\W{{0,4}}(\d{{1,3}})(?!\d)" if label_first else
                       rf"(?<!\d)(\d{{1,3}})\s*(?:x|min(?:utes?)?|times|分钟|次)?\s*(?:of )?(?:{words})")
            if match := re.search(pattern, rest, re.I):
                row[key] = match[1]
        numbers = re.findall(r"(?<![\w.])\d{1,3}(?![\w.])", rest)
        if not set(row) & set(_LABELED) and len(numbers) in {2, 4} and not re.search(r"[A-Za-z一-鿿]", rest):
            row.update(zip(("awakenings", "awake", "deep", "rem"), numbers))  # The order of our own file.
        rows.append(row)
    if not rows:
        if dates:
            return [], problems
        return None
    nights = []
    day_first = _day_first([row[key] for row in rows for key in ("date", "start") if key in row])
    for row in rows:
        fields = ("date", "start", "end", *_LABELED)
        columns = {key: key for key in fields if key in row}
        if day_first is not None:  # The whole file settles 05/11 versus 11/05.
            for key in ("date", "start", "end"):
                if key in row and (match := re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})(.*)", row[key])):
                    a, b = (match[2], match[1]) if day_first else (match[1], match[2])
                    row[key] = f"{match[3]}-{a}-{b}{match[4]}"
        found, wrong = _rows_to_nights([row], columns, row["row"], "lines")
        nights += found
        problems += wrong
    return nights, sorted(problems)


def _flat(value, prefix="", depth=0):
    if isinstance(value, dict) and depth < 5:
        result = {}
        for key, item in value.items():
            result.update(_flat(item, f"{prefix} {key}".strip(), depth + 1))
        return result
    return {} if isinstance(value, (list, dict)) else {prefix: value}


def _lists(value, depth=0):
    """Every list of objects in a JSON file, outermost first."""
    if isinstance(value, list):
        if value and all(isinstance(item, dict) for item in value[:20]):
            yield value
    elif isinstance(value, dict) and depth < 4:
        for item in value.values():
            yield from _lists(item, depth + 1)


def _read_json(text):
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise EntryError("file_unreadable") from None
    candidates = list(_lists(data)) or ([[data]] if isinstance(data, dict) else [])
    for items in candidates:
        rows = [_flat(item) for item in items[:MAX_ROWS] if isinstance(item, dict)]
        names = list(dict.fromkeys(name for row in rows for name in row))
        columns = _columns(names)
        if columns.get("asleep") and _plain(columns["asleep"]) == "duration" and "log id" in {_plain(name) for name in names}:
            del columns["asleep"]  # Fitbit's "duration" is the time in bed in milliseconds.
        if _usable(columns):
            return _rows_to_nights(rows, columns, 1, "json")
    return None


# --- Apple Health ------------------------------------------------------------

_APPLE = re.compile(rb'<Record[^>]*type="HKCategoryTypeIdentifierSleepAnalysis"[^>]*>')
_ATTRIBUTE = re.compile(r'(\w+)="([^"]*)"')
_GAP = timedelta(minutes=60)  # A longer break starts a new sleep.


def _read_apple(stream):
    """Sleep samples from export.xml, read as a stream: these files can be huge.

    Only the sleep records are matched as text, so no XML entity is ever expanded.
    """
    samples, tail, size = {}, b"", 0
    while chunk := stream.read(1 << 20):
        size += len(chunk)
        if size > MAX_XML_BYTES:
            raise EntryError("file_too_large")
        data = tail + chunk
        cut = data.rfind(b">") + 1
        tail = data[cut:][-100_000:]
        for match in _APPLE.finditer(data, 0, cut):
            item = dict(_ATTRIBUTE.findall(match.group().decode("utf-8", "replace")))
            kind = item.get("value", "").removeprefix("HKCategoryValueSleepAnalysis")
            try:
                # Wall-clock time as written, whatever the time zone was.
                begins, ends = (datetime.strptime(item[key][:19], "%Y-%m-%d %H:%M:%S") for key in ("startDate", "endDate"))
                if not (2000 <= begins.year and ends.year < 2200):
                    continue
            except (KeyError, ValueError):
                continue
            if ends > begins:
                samples.setdefault(item.get("sourceName", ""), []).append((begins, ends, kind))
    nights, only_bed = [], 0
    for parts in samples.values():
        asleep = sorted(part for part in parts if part[2].startswith("Asleep"))
        if not asleep:
            only_bed += 1
            continue
        groups = []
        for part in asleep:
            if groups and part[0] - max(p[1] for p in groups[-1][-8:]) <= _GAP:
                groups[-1].append(part)
            else:
                groups.append([part])
        waking = sorted(part for part in parts if part[2] == "Awake")
        for group in groups:
            staged = any(part[2] in {"AsleepDeep", "AsleepREM", "AsleepCore"} for part in group)
            begins, ends = group[0][0], max(part[1] for part in group)
            total, reached = timedelta(), begins
            for start, end, _ in group:  # Overlapping samples count once.
                total += max(timedelta(), end - max(start, reached))
                reached = max(reached, end)
            length = {kind: sum((end - start for start, end, value in group if value == kind), timedelta()) for kind in ("AsleepDeep", "AsleepREM")}
            minutes = {kind: int(value.total_seconds() / 60 + .5) for kind, value in length.items()}
            inside = [part for part in waking if part[0] >= begins and part[1] <= ends]
            nights.append(_Night(len(nights) + 1, begins, ends, asleep=int(total.total_seconds() / 60 + .5), awakenings=len(inside) if waking else None,
                                 deep=minutes["AsleepDeep"] if staged else None, rem=minutes["AsleepREM"] if staged else None, light=0 if staged else None))
    if not nights:
        raise EntryError("only_time_in_bed" if only_bed else "no_sleep_in_file")
    return nights, []


# --- from what the file says to saved nights -----------------------------------

def _to_record(night, today, notes):
    start, end = (moment.replace(second=0, microsecond=0) for moment in (night.start, night.end))
    elapsed = int((end.replace(tzinfo=BERLIN).astimezone(timezone.utc) - start.replace(tzinfo=BERLIN).astimezone(timezone.utc)).total_seconds() // 60)
    if not 0 < elapsed <= MAX_HOURS * 60:
        raise EntryError("too_long")
    asleep, awake = night.asleep, night.awake
    stages = (night.deep, night.light, night.rem)
    if asleep is None and None not in stages:
        asleep = sum(stages)
    if asleep is not None:
        if asleep > elapsed + 3 or asleep == 0:
            raise EntryError("times_disagree")
        asleep = min(asleep, elapsed)
        if awake is not None and elapsed - asleep - awake > 5:
            # Time in bed before sleep: the night really began this much later.
            start += timedelta(minutes=elapsed - asleep - awake)
            elapsed = asleep + awake
        awake = elapsed - asleep
    count = night.awakenings
    if count is not None and awake is not None and ((count == 0) != (awake == 0) or count > awake):
        count = None  # The file contradicts itself, so the count can't be trusted.
    deep, rem = (night.deep, night.rem) if night.deep is not None and night.rem is not None else (None, None)
    if deep == rem == 0 and not night.light:
        deep = rem = None
    record = build_record(end.date(), start.time(), end.time(), count, awake, deep, rem, today=today)
    for code, missing in (("no_awake", awake is None), ("no_awakenings", awake is not None and count is None), ("no_stages", deep is None), ("in_bed", night.in_bed and night.asleep is None)):
        if missing:
            notes[code] = notes.get(code, 0) + 1
    return record


def _choose(nights, problems, today, kind):
    """One main sleep per waking date; shorter sleeps on the same date are left out."""
    by_day = {}
    for night in nights:
        by_day.setdefault(night.end.date(), []).append(night)
    records, notes, problems, shorter = [], {}, list(problems), 0
    for day in sorted(by_day):
        ranked = sorted(by_day[day], key=lambda n: (n.main is not False, n.main is True, (n.end - n.start) > timedelta(hours=3) and n.deep is not None, n.end - n.start), reverse=True)
        saved = None
        for night in ranked:
            if saved is not None:
                # The same sleep reported twice is not a nap.
                shorter += not (night.start < saved.end and saved.start < night.end)
                continue
            if night.main is False:
                shorter += 1
                continue
            try:
                records.append(_to_record(night, today, notes))
                saved = night
            except EntryError as exc:
                problems.append((night.row, exc.code))
    if shorter:
        notes["shorter_left_out"] = shorter
    return Found(tuple(records), tuple(sorted(problems)), notes, kind)


def _zip_nights(content):
    """(nights, problems, kind) from an export archive: Apple Health, Takeout, Garmin…"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
        entries = [info for info in archive.infolist() if not info.is_dir()]
        apple = [info for info in entries if re.search(r"(?:^|/)export\.xml$", info.filename, re.I)]
        if apple:
            with archive.open(apple[0]) as stream:
                return *_read_apple(stream), "apple"
        # Every file that could hold sleep; names in exports contain "sleep".
        likely = [info for info in entries if re.search(r"\.(?:json|csv|txt|tsv)$", info.filename, re.I)]
        named = [info for info in likely if re.search(r"sleep|睡眠", info.filename, re.I)]
        nights, problems, left = [], [], MAX_TEXT_BYTES * 3
        for info in (named or likely)[:MAX_ZIP_FILES]:
            if info.file_size > min(MAX_TEXT_BYTES, left):
                raise EntryError("file_too_large")
            with archive.open(info) as stream:
                data = stream.read(MAX_TEXT_BYTES + 1)
            left -= len(data)
            try:
                found, wrong, _ = _text_nights(info.filename, data)
            except EntryError:
                continue  # Other files in an export are not about nights.
            nights += found
            problems += wrong
        return nights, problems, "zip"
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, ValueError) as exc:
        if isinstance(exc, EntryError):
            raise
        raise EntryError("file_unreadable") from None


def _text_nights(name, content):
    text = _decode(content)
    if not text.strip():
        raise EntryError("no_sleep_in_file")
    if name.lower().endswith(".json") or text.lstrip()[:1] in "[{":
        found, kind = _read_json(text), "json"
    else:
        found, kind = _read_table(text), "table"
        if found is None:
            found, kind = _read_lines(text), "lines"
    if found is None:
        raise EntryError("file_columns")
    return *found, kind


def read_file(name, content, *, today):
    """Everything usable in an uploaded file. Raises EntryError when there is nothing."""
    if content[:4] == b"PK\x03\x04":
        nights, problems, kind = _zip_nights(content)
    elif b"<HealthData" in content[:200_000] or name.lower().endswith(".xml"):
        nights, problems = _read_apple(io.BytesIO(content))
        kind = "apple"
    else:
        nights, problems, kind = _text_nights(name, content)
    found = _choose(nights, problems, today, kind)
    if not found.records and not found.problems:
        raise EntryError("no_sleep_in_file")
    return found


def sample_file(today):
    """A made-up two-week export in a common watch layout, for trying the upload. The last nights start late."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(("Start Time", "End Time", "Minutes Asleep", "Minutes Awake", "Number of Awakenings", "Time in Bed", "Minutes REM Sleep", "Minutes Light Sleep", "Minutes Deep Sleep"))
    for back in range(13, -1, -1):
        day = today - timedelta(days=back)
        late = 125 if back < 4 else 0  # The last nights drift late, so the assistant has something to notice.
        asleep, awake = 395 + (back * 37) % 90 - late * 2 // 3, 8 + (back * 11) % 22
        deep, rem = 58 + (back * 13) % 34, 80 + (back * 17) % 36
        end = datetime.combine(day, time(7)) + timedelta(minutes=(back * 23) % 40 + late // 3)
        start = end - timedelta(minutes=asleep + awake)
        writer.writerow((f"{start:%Y-%m-%d %H:%M}", f"{end:%Y-%m-%d %H:%M}", asleep, awake, 1 + back % 4, asleep + awake, rem, asleep - deep - rem, deep))
    return output.getvalue()
