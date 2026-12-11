"""Files from watches and health apps: what is read, refused, or left unknown.

The layouts follow published descriptions of each export; the nights are made up.
"""

import io
import json
import random
import zipfile
from datetime import date, time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from sleeplens import own_records
from sleeplens.analysis import analyze_sleep
from sleeplens.own_records import EntryError, OwnRecords, form_values
from sleeplens.presentation import render_detail_facts
from sleeplens.records_page import ERRORS, NOTES
from sleeplens.watch_import import read_file, sample_file

TODAY = date(2026, 11, 26)
APP = str(Path(__file__).parents[1] / "app.py")


def read(name, content):
    return read_file(name, content.encode("utf-8") if isinstance(content, str) else content, today=TODAY)


def values(record):
    row = form_values(record)
    return (f"{row['fell_asleep']:%H:%M}", f"{row['woke_up']:%H:%M}", record.sleep_min, row["awakenings"], row["awake_min"], row["deep_min"], row["rem_min"])


def only(name, content):
    found = read(name, content)
    assert len(found.records) == 1 and not found.problems
    return values(found.records[0])


def zipped(**files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name.replace("__", "/").replace("_dot_", "."), content)
    return output.getvalue()


def apple(*samples, source="Watch"):
    return "<?xml version='1.0'?>\n<HealthData>\n" + "".join(
        f'<Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="{item[3] if len(item) > 3 else source}" startDate="2026-11-{item[0]}:00 +0100" '
        f'endDate="2026-11-{item[1]}:00 +0100" value="HKCategoryValueSleepAnalysis{item[2]}"/>\n' for item in samples) + "</HealthData>"


FITBIT_HEAD = "Sleep\nStart Time,End Time,Minutes Asleep,Minutes Awake,Number of Awakenings,Time in Bed,Minutes REM Sleep,Minutes Light Sleep,Minutes Deep Sleep\n"
FITBIT_JSON = [
    {"logId": 1, "dateOfSleep": "2026-11-25", "startTime": "2026-11-24T23:15:30.000", "endTime": "2026-11-25T07:05:00.000", "duration": 28170000,
     "minutesAsleep": 430, "minutesAwake": 39, "mainSleep": True, "levels": {"summary": {"deep": {"minutes": 70}, "light": {"minutes": 270}, "rem": {"minutes": 90}, "wake": {"count": 22, "minutes": 39}}}},
    {"logId": 2, "dateOfSleep": "2026-11-25", "startTime": "2026-11-25T14:00:00.000", "endTime": "2026-11-25T15:00:00.000", "duration": 3600000, "minutesAsleep": 55, "minutesAwake": 5, "mainSleep": False}]
NIGHT = apple(("24 23:30", "25 00:30", "AsleepCore"), ("25 00:30", "25 01:30", "AsleepDeep"), ("25 01:30", "25 01:40", "Awake"), ("25 01:40", "25 05:00", "AsleepCore"),
              ("25 05:00", "25 06:30", "AsleepREM"), ("24 22:30", "25 07:00", "InBed", "iPhone"), ("25 14:00", "25 14:30", "AsleepCore"))


@pytest.mark.parametrize("name,content,expected", [
    ("fitbit.csv", FITBIT_HEAD + '"2026-11-24 11:15PM","2026-11-25 7:05AM","430","40","12","470","90","270","70"\n', ("23:15", "07:05", 430, 12, 40, 70, 90)),
    ("fitbit.csv", FITBIT_HEAD + '"2026-11-24 11:15PM","2026-11-25 7:05AM","430","40","12","470","N/A","N/A","N/A"\n', ("23:15", "07:05", 430, 12, 40, None, None)),
    ("sleep.json", json.dumps(FITBIT_JSON), ("23:15", "07:05", 430, 22, 40, 70, 90)),
    ("sleepData.json", json.dumps([{"calendarDate": "2026-11-25", "sleepStartTimestampGMT": "2026-11-24T22:15:00.0", "sleepEndTimestampGMT": "2026-11-25T06:05:00.0",
                                    "deepSleepSeconds": 4200, "lightSleepSeconds": 16200, "remSleepSeconds": 5400, "awakeSleepSeconds": 2400, "awakeCount": 3}]), ("23:15", "07:05", 430, 3, 40, 70, 90)),
    ("ring.csv", "date,bedtime_start,bedtime_end,total_sleep_duration,awake_time,deep_sleep_duration,rem_sleep_duration\n"
                 "2026-11-25,2026-11-24T23:00:00+01:00,2026-11-25T07:00:00+01:00,27000,1800,4800,6000\n", ("23:00", "07:00", 450, None, 30, 80, 100)),
    ("band.csv", "Sleep onset,Wake onset,Asleep duration (min),Deep (SWS) duration (min),REM duration (min),Nap\n2026-11-24 23:00:00,2026-11-25 07:00:00,450,80,100,false\n", ("23:00", "07:00", 450, None, 30, 80, 100)),
    ("semicolon.csv", "date;fell asleep;woke up;sleep duration\n25.11.2026;23:00;07:00;7h 30min\n", ("23:00", "07:00", 450, None, 30, None, None)),
    ("tabs.tsv", "Date\tBedtime\tWake time\n2026/11/25\t11:00 PM\t7:00 AM\n", ("23:00", "07:00", 480, None, None, None, None)),
    ("chinese.csv", "日期,入睡时间,醒来时间,睡眠时长,深睡,快速眼动\n2026-11-25,23:15,07:05,7小时30分,80,100\n", ("23:15", "07:05", 450, None, 20, 80, 100)),
    ("notes.txt", "my sleep\n\n2026-11-25 23:15 07:05\n", ("23:15", "07:05", 470, None, None, None, None)),
    ("notes.txt", "2026-11-25 11:30pm - 6:50am deep 60 rem 80 awake 10", ("23:30", "06:50", 430, None, 10, 60, 80)),
    ("notes.txt", "2026-11-25 11:30pm - 6:50am, 60 min deep, 80 min rem, 10 min awake", ("23:30", "06:50", 430, None, 10, 60, 80)),
    ("notes.txt", "2026年11月25日 23:15睡 07:05醒，夜醒2次", ("23:15", "07:05", 470, 2, None, None, None)),
    ("notes.txt", "2026-11-25 23:00 07:00 2 20 80 100".encode("utf-16"), ("23:00", "07:00", 460, 2, 20, 80, 100)),
    ("export.xml", NIGHT, ("23:30", "06:30", 410, 1, 10, 60, 90)),
    ("export.zip", zipped(apple_health_export__export_dot_xml=NIGHT), ("23:30", "06:30", 410, 1, 10, 60, 90)),
    ("takeout.zip", zipped(Takeout__sleep_dot_json=json.dumps(FITBIT_JSON), Takeout__steps_dot_json="[]"), ("23:15", "07:05", 430, 22, 40, 70, 90)),
])
def test_the_same_night_is_read_from_many_layouts(name, content, expected):
    assert only(name, content) == expected


@pytest.mark.parametrize("name,content,code", [
    ("a.csv", "a,b\n1,2\n", "file_columns"), ("a.json", '[{"steps":3}]', "file_columns"), ("a.csv", b"\xff\xfe\x00", "file_unreadable"), ("a.json", "{broken", "file_unreadable"),
    ("a.txt", "", "no_sleep_in_file"), ("a.zip", b"PK\x03\x04junk", "file_unreadable"), ("a.zip", zipped(readme_dot_md="hi"), "no_sleep_in_file"),
    ("a.csv", b"x" * 21_000_000, "file_too_large"), ("a.xml", apple(("24 22:30", "25 07:00", "InBed")), "only_time_in_bed"), ("a.xml", "<HealthData></HealthData>", "no_sleep_in_file")])
def test_unusable_files_are_refused_with_a_reason(name, content, code):
    with pytest.raises(EntryError) as caught:
        read(name, content)
    assert caught.value.code == code and code in ERRORS


def test_good_rows_are_kept_and_bad_ones_named():
    found = read("a.csv", "date,fell_asleep,woke_up,sleep min\n2026-11-20,23:00,07:00,470\n2026-11-21,late,07:00,\n\n2027-01-01,23:00,07:00,\n2026-11-22,23:00,07:00,900\n2026-13-40,23:00,07:00,\n")
    assert [record.record_date for record in found.records] == [date(2026, 11, 20)]
    assert dict(found.problems) == {3: "missing_times", 5: "future_date", 6: "times_disagree", 7: "bad_date"}
    assert set(dict(found.problems).values()) <= set(ERRORS) and set(found.notes) <= set(NOTES)


def test_day_and_month_order_is_read_from_the_file_or_not_at_all():
    assert read("a.txt", "05/11/2026 23:15 07:05\n").problems == ((1, "ambiguous_date"),)
    for text, expected in (("11/05/2026 23:15 07:05\n11/25/2026 23:15 07:05", [5, 25]), ("05/11/2026 23:15 07:05\n25/11/2026 23:15 07:05", [5, 25])):
        assert [record.record_date.day for record in read("a.txt", text).records] == expected


@pytest.mark.parametrize("row", ["0001-01-01 00:10,0001-01-01 07:00", "9999-12-31 23:00,9999-12-31 23:59"])
def test_placeholder_dates_are_reported_not_fatal(row):
    assert read("a.csv", f"start,end\n{row}\n").problems == ((2, "bad_date"),)


def test_time_before_falling_asleep_is_not_counted_as_being_awake():
    """In bed from 22:30, 430 asleep and 40 awake until 07:05: asleep at 23:15."""
    assert only("a.csv", "start time,end time,minutes asleep,minutes awake\n2026-11-24 22:30,2026-11-25 07:05,430,40\n")[:5] == ("23:15", "07:05", 430, None, 40)


def test_a_nap_is_left_out_and_a_lone_nap_is_not_a_night():
    found = read("sleep.json", json.dumps(FITBIT_JSON))
    assert found.notes["shorter_left_out"] == 1
    with pytest.raises(EntryError):
        read("sleep.json", json.dumps(FITBIT_JSON[1:]))


def test_two_apple_sources_do_not_double_a_night():
    phone = ("24 23:00", "25 07:00", "AsleepUnspecified", "Phone app")
    found = read("export.xml", NIGHT.replace("</HealthData>", apple(phone).split("<HealthData>\n")[1]))
    assert values(found.records[0])[2:] == (410, 1, 10, 60, 90)


def test_xml_is_never_expanded():
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]>' + NIGHT.split("\n", 1)[1].replace('"Watch"', '"&b;"')
    assert len(read("export.xml", bomb).records) == 1


def test_damaged_files_only_ever_give_a_stated_reason():
    sources = [("a.csv", sample_file(TODAY).encode()), ("a.json", json.dumps(FITBIT_JSON).encode()), ("a.xml", NIGHT.encode()), ("a.txt", b"2026-11-25 23:15 07:05 deep 60 rem 70"),
               ("a.zip", zipped(apple_health_export__export_dot_xml=NIGHT))]
    rng = random.Random(4)
    for _ in range(600):
        name, content = rng.choice(sources)
        data = bytearray(content)
        for _ in range(rng.randint(1, 12)):
            data[rng.randrange(len(data))] = rng.randrange(256)
        try:
            found = read(name, bytes(data[:rng.randint(1, len(data))]))
        except EntryError as exc:
            assert exc.code in ERRORS
        else:
            assert all(code in ERRORS for _, code in found.problems) and all(record.record_date <= TODAY for record in found.records)


def test_the_sample_file_works_and_survives_a_round_trip():
    found = read("sample.csv", sample_file(TODAY))
    assert len(found.records) == 14 and not found.problems and not found.notes and found.records[-1].record_date == TODAY
    own, copy = OwnRecords(), OwnRecords()
    assert own.add_all(found.records) == 0
    assert read("mine.csv", own.to_csv()).records == own.records and copy.restore(own.to_json(), today=TODAY) == 14 and copy.records == own.records


# --- unknown is not zero -----------------------------------------------------
def test_missing_awakenings_are_unknown_and_stay_so():
    own = OwnRecords()
    own.add_all(read("a.csv", "date,start,end,awakenings,awake\n2026-11-25,23:00,07:00,,\n2026-11-26,23:00,07:00,3,30\n").records)
    copy = OwnRecords()
    copy.restore(own.to_json(), today=TODAY)
    assert own.records[0].night_awakenings is None and copy.records == own.records
    with own_records.using(own):
        both = analyze_sleep("ME", "2026-11-20", "2026-11-26", False)["current"]
        assert (both["mean_night_awakenings"], both["awakening_nights"], both["mean_awake_min"], both["detail_nights"]) == (3, 1, 30, 2)
        result = analyze_sleep("ME", "2026-11-25", "2026-11-25", False)
    assert result["current"]["mean_night_awakenings"] is None
    for language, expected in (("English", "don't say how often you woke"), ("Chinese", "没有夜醒次数")):
        assert expected in render_detail_facts(result, {"awakenings"}, language)


# --- the page ------------------------------------------------------------------
@pytest.mark.parametrize("language,ask,expected", [("English", "How often did I wake up last night?", "know"), ("中文", "昨晚我睡了多久？", "小时")])
def test_upload_look_add_then_ask(monkeypatch, language, ask, expected):
    for module in ("agent", "analysis", "dashboard", "records_page", "web"):
        monkeypatch.setattr(f"sleeplens.{module}.berlin_today", lambda: TODAY)
    app = AppTest.from_file(APP, default_timeout=30).run()
    app.session_state["view_mode"] = "records"
    app.session_state["ui_language"] = language
    app.run()
    app.file_uploader[0].upload("watch.csv", sample_file(TODAY).encode(), "text/csv").run()
    assert not app.exception and not app.error
    assert not app.session_state["own_records"]  # Nothing is saved before "Add".
    app.button(key="import_records").click().run()
    assert not app.exception and "14" in app.success[0].value and len(app.session_state["own_records"]) == 14
    app.run()
    assert not app.exception and app.session_state["dashboard"].selection["profile_id"] == "ME"
    app.file_uploader[0].upload("wrong.csv", b"a,b\n1,2\n", "text/csv").run()
    assert not app.exception and app.error[0].value == ERRORS["file_columns"][language == "中文"]


def test_a_night_with_unknown_awakenings_can_be_edited_without_becoming_zero(monkeypatch):
    for module in ("agent", "analysis", "dashboard", "records_page", "web"):
        monkeypatch.setattr(f"sleeplens.{module}.berlin_today", lambda: TODAY)
    own = OwnRecords()
    own.add_all(read("a.csv", "date,start,end\n2026-11-26,23:00,07:00\n").records)
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["own_records"] = own
    app.session_state["view_mode"] = "records"
    app.run()
    app.time_input[0].set_value(time(22, 0))
    app.button(key="save_entry").click().run()
    assert not app.exception and own.records[0].sleep_min == 540 and own.records[0].night_awakenings is None
