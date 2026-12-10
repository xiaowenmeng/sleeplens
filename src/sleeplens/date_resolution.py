"""Resolve explicit waking dates before applying page-period defaults."""
import re
from datetime import date, timedelta


MONTHS = {name: number for number, names in enumerate((
    "january jan", "february feb", "march mar", "april apr", "may", "june jun", "july jul", "august aug",
    "september sept sep", "october oct", "november nov", "december dec"), 1) for name in names.split()}
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
_ENGLISH_DATE = re.compile(
    rf"\b(?P<m1>{_MONTH})\.?\s+(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?(?!\d|:)(?:,?\s+(?P<y1>\d{{4}}))?\b|"
    rf"\b(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m2>{_MONTH})\b(?:,?\s+(?P<y2>\d{{4}}))?", re.I)


_WEEKDAYS = {name: number for number, names in enumerate((
    "monday mon 一", "tuesday tue tues 二", "wednesday wed 三", "thursday thu thurs 四", "friday fri 五", "saturday sat 六", "sunday sun 日 天")) for name in names.split()}
_WEEKDAY = re.compile(
    r"(?<!每)(?<!每个)(?P<which>上|这|本)?(?:个)?(?:周|星期|礼拜)(?P<zh>[一二三四五六日天])(?!\s*(?:到|至|-|—))(?P<zhnight>(?:的)?(?:晚上|夜里|夜晚|晚))?|"
    r"\b(?P<last>last |on |this )?(?P<en>monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues?|wed|thurs?|fri)\b(?!s|\s*(?:to|through|-|–))(?P<ennight> (?:night|evening))?", re.I)
_COUNT = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7}
_AGO = re.compile(r"\b(?P<en>\d{1,2}|one|two|three|four|five|six|seven) (?P<unit>days?|nights?) ago\b|(?P<zh>\d{1,2}|[一两二三四五六七])\s*(?:天|晚)(?:之)?前(?!后|的?(?:记录|数据)?(?:到|至))", re.I)


def _relative_day(question, today):
    """"On Monday", "Monday night", "two nights ago": one waking date, or None.

    A named night ends the next morning, like "December 7 night". A bare weekday
    is the most recent such waking date, today included.
    """
    if re.search(r"(?:周|星期|礼拜)[一二三四五六日天]\s*(?:到|至|-|—)|day\s*(?:to|through|-|–)\s*\w+day\b", question, re.I):
        return None  # A range such as "Monday to Friday" is not one night.
    if len(list(_WEEKDAY.finditer(question))) == 1 and (match := _WEEKDAY.search(question)):
        target = _WEEKDAYS[(match["zh"] or match["en"]).lower()]
        if match["which"] == "上":
            day = today - timedelta(days=today.weekday() + 7 - target)
        else:
            day = today - timedelta(days=(today.weekday() - target) % 7)
        if match["zhnight"] or match["ennight"]:
            # "Monday night" ended on Tuesday; tonight's has not happened.
            day = day + timedelta(days=1) if day < today else day - timedelta(days=6)
        return day
    if match := _AGO.search(question):
        raw = (match["en"] or match["zh"]).lower()
        count = int(raw) if raw.isdigit() else _COUNT[raw]
        # "One night ago" is last night, which ended this morning.
        nights = (match["unit"] or "").lower().startswith("night") or "晚" in match.group()
        return today - timedelta(days=count - 1 if nights else count)
    return None


def two_nights(question, *, today):
    """Two single waking dates named together ("last night and the night before"), oldest first."""
    if re.search(r"\d\s*(?:日|号)?\s*(?:至|到|~|—|–|\bto\b|\bthrough\b|\buntil\b|\s-\s)\s*[\da-z]|\bbetween\b|\bfrom\b.{0,25}\bto\b|[一二三四五六日天]\s*(?:至|到)\s*(?:周|星期)|"
                 r"\bweeks?\b|(?:一|两|本|这|上|每)(?:个)?(?:周|星期|礼拜)(?![一二三四五六日天])", question, re.I):
        return None  # A range or a week, not two separate nights.
    found, text = set(), question
    for pattern, back in ((r"(?<![以之提睡目先])前[天晚](?:晚上)?|\b(?:the )?night before last\b|\b(?:the )?(?:night|day) before(?: yesterday| that| it)?\b", 1),
                          (r"昨晚|昨天晚上|昨夜|昨天|\blast night\b|\byesterday\b", 0)):
        if re.search(pattern, text, re.I):
            found.add(today - timedelta(days=back))
            text = re.sub(pattern, " ", text, flags=re.I)
    try:
        for match in re.finditer(r"(?<!\d)(?:(\d{4})\s*[-/年]\s*)?(\d{1,2})\s*[-/月]\s*(\d{1,2})(?!\d)", text):
            year, month, day = match.groups()
            found.add(date(int(year) if year else _recent_year(today.year, int(month), int(day), today), int(month), int(day)))
        for match in _ENGLISH_DATE.finditer(text):
            month, day, year = MONTHS[(match["m1"] or match["m2"]).lower()], int(match["d1"] or match["d2"]), match["y1"] or match["y2"]
            found.add(date(int(year) if year else _recent_year(today.year, month, day, today), month, day))
    except ValueError:
        return None
    for match in _WEEKDAY.finditer(text):
        if resolved := _relative_day(match.group(), today):
            found.add(resolved)
    return tuple(day.isoformat() for day in sorted(found)) if len(found) == 2 else None


def _within(anchors, year, month, day):
    try:
        return min(anchors) <= date(year, month, day) <= max(anchors)
    except ValueError:
        return False


def _recent_year(year, month, day, today):
    """In early January, "December 28" without a year means last December."""
    try:
        return year - 1 if date(year, month, day) > today + timedelta(days=1) and date(year - 1, month, day) <= today else year
    except ValueError:
        return year


def explicit_period(question, *, today, selection=None, previous=None):
    """Return (period, source, error); never fall back after an invalid date.

    An omitted year uses a confirmed/page period's year, then today's year.
    A month/day within a cross-year selected period uses that actual year.
    """
    selection = selection if isinstance(selection, dict) else {}
    previous = previous or {}
    reference = previous.get("resolved_period") or [selection.get("start_date"), selection.get("end_date")]
    anchors = []
    for value in reference:
        try:
            anchors.append(date.fromisoformat(value))
        except (TypeError, ValueError):
            pass
    years = sorted({anchor.year for anchor in anchors}) or [today.year]
    default_year = anchors[0].year if anchors else today.year
    matches = []
    full = r"(?<!\d)(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*(?:日|号)?(?!\d)"
    for match in re.finditer(full, question):
        matches.append((match.start(), match.end(), tuple(map(int, match.groups())), "explicit_year"))
    short = r"(?<![\d./-])(\d{1,2})\s*[./月]\s*(\d{1,2})\s*(日|号)?(?!\d)"
    for match in re.finditer(short, question):
        if any(start <= match.start() < end for start, end, *_ in matches):
            continue
        after = question[match.end():]
        if re.match(r"\s*(?:次|分钟|小时|%|percent|hours?|minutes?)", after, re.I):
            continue  # A measured quantity such as 1.3 awakenings is not a date.
        if not match.group(3) and not (match.start() == 0 or re.search(r"查|看|日期|记录|这天|那天", question[:match.start()])):
            continue
        month, day = map(int, match.groups()[:2])
        candidates = []
        for year in years:
            try:
                candidate = date(year, month, day)
                if anchors and min(anchors) <= candidate <= max(anchors):
                    candidates.append(candidate)
            except ValueError:
                pass
        year = candidates[0].year if len(candidates) == 1 else default_year
        matches.append((match.start(), match.end(), (_recent_year(year, month, day, today), month, day), "context_year" if anchors else "current_year"))
    for match in _ENGLISH_DATE.finditer(question):
        name = match["m1"] or match["m2"]
        if name == "may":
            continue  # "I may 2..." is a verb; the month is capitalized.
        month, day, year = MONTHS[name.lower()], int(match["d1"] or match["d2"]), match["y1"] or match["y2"]
        if year:
            matches.append((match.start(), match.end(), (int(year), month, day), "explicit_year"))
        else:
            inside = [y for y in years if anchors and _within(anchors, y, month, day)]
            chosen = inside[0] if len(inside) == 1 else _recent_year(default_year, month, day, today)
            matches.append((match.start(), match.end(), (chosen, month, day), "context_year" if anchors else "current_year"))
    if not matches:
        if re.search(r"今晚|今夜|今天晚上|\btonight\b|\bthis evening\b", question, re.I):
            day = today + timedelta(days=1)
            return (day.isoformat(), day.isoformat()), "tonight_waking_date", None
        # A night belongs to the date of waking. "The night before last" ended
        # yesterday morning. Check it before "yesterday"/"last night".
        if re.search(r"(?<![以之提睡目先])前天|\bthe night before last\b|\bday before yesterday\b", question, re.I):
            day = today - timedelta(days=1)
            return (day.isoformat(), day.isoformat()), "night_before_last_waking_date", None
        if re.search(r"昨晚|昨天晚上|昨夜|last night", question, re.I):
            return (today.isoformat(), today.isoformat()), "last_night_waking_date", None
        # For sleep, "yesterday" means the night that started yesterday
        # evening, i.e. the one the user woke from this morning.
        if re.search(r"昨天|昨日|yesterday", question, re.I):
            return (today.isoformat(), today.isoformat()), "yesterday", None
        relative = _relative_day(question, today)
        if relative:
            return (relative.isoformat(), relative.isoformat()), "relative_day", None
        if re.search(r"(?<!\d)\d{1,2}\s*(?:日|号)(?!\d)", question):
            return None, "day_without_month", "missing_month"
        return None, None, None
    matches.sort()
    try:
        days = [date(*parts) for _, _, parts, _ in matches]
    except ValueError:
        return None, "explicit_date", "invalid_date"
    if len(days) > 2:
        return None, "explicit_date", "multiple_dates"
    if len(days) == 1:
        day = days[0]
        tail = question[matches[0][1]:]
        abbreviated_end = re.match(r"\s*(?:到|至|—|–|~|-|to\b|through\b|until\b)\s*(\d{1,2})\s*(?:日|号|st|nd|rd|th)?(?!\d)", tail)
        if abbreviated_end:
            try:
                end = date(day.year, day.month, int(abbreviated_end.group(1)))
            except ValueError:
                return None, "explicit_date_range", "invalid_date"
            if (end - day).days not in {0, 6, 13}:
                return None, "explicit_date_range", "unsupported_range"
            return (day.isoformat(), end.isoformat()), "explicit_date_range", None
        # With an explicit evening, the associated waking date is next day.
        before = question[:matches[0][0]]
        if (re.match(r"\s*(?:的)?(?:晚上|当晚|夜里)", tail) or re.match(r"\s*(?:at\s+)?(?:night|evening)\b", tail, re.I)
                or re.search(r"\b(?:night|evening) of\s*(?:the\s*)?$", before, re.I)):
            try:
                day += timedelta(days=1)
            except OverflowError:
                return None, "explicit_date", "invalid_date"
            source = "explicit_sleep_evening"
        else:
            source = matches[0][3]
        return (day.isoformat(), day.isoformat()), source, None
    if (days[1] - days[0]).days not in {0, 6, 13}:
        return None, "explicit_date_range", "unsupported_range"
    return tuple(day.isoformat() for day in days), "explicit_date_range", None
