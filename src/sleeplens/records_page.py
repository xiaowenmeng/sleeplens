"""The "My records" page: fill in, upload, correct, back up and delete your own nights."""

import hashlib
from datetime import timedelta

import pandas as pd
import streamlit as st

from sleeplens.analysis import berlin_today, current_dataset
from sleeplens.data import PROFILE_IDS, DataQualityError
from sleeplens.about_you import ACTIVITY_TEXT
from sleeplens.own_records import ACTIVITY, AGES, MAX_NIGHTS, WEIGHTS, EntryError, build_record, form_values
from sleeplens.presentation import friendly_date, friendly_range, sleep_length
from sleeplens.watch_import import FILE_TYPES, read_file, sample_file


TEXT = {
    "English": {
        "title": "My sleep records",
        "intro": "Upload a file from your watch or health app, or fill in your nights by hand. Then ask the assistant about them: it answers from whatever is saved on this page.",
        "privacy": "The server processes uploads. The AI service may receive relevant records and profile details when you ask a question.",
        "storage": "Browser storage is optional under “Back up or delete”.",
        "not_logged": "Shared sessions do not save records in the browser. Download a CSV before leaving if you want a copy of your nights.",
        "logged": "Sharing mode is off, so questions and the records used to answer them are also logged in the app's artifacts folder.",
        "preview": "Use fictional data only. Never enter or upload real personal or health information.",
        "form": "Add or change a night", "day": "Date you woke up",
        "day_help": "A night belongs to the morning it ended. Last night's sleep goes under today.",
        "asleep": "Fell asleep at", "awake": "Woke up at", "times": "24-hour time, Berlin time zone.",
        "awakenings": "Times you woke in the night", "unknown_help": "Leave it empty if you don't know.", "awake_min": "Minutes awake in the night",
        "stages": "**Sleep stages (optional).** If your watch shows them, enter both. Light sleep is worked out as the rest.",
        "deep": "Deep sleep (min)", "rem": "REM sleep (min)",
        "save": "Save night", "update": "Save changes", "delete": "Delete this night", "exists": "You already have this night. Change anything below and save.",
        "saved": "Saved. Night ending {day}: {length} asleep.", "deleted": "Deleted the night ending {day}.", "ask": "Ask about my sleep",
        "list": "Your nights", "empty": "Nothing here yet. The nights you add above will show up here.",
        "about": "About you (optional)", "about_note": "This lets answers fit you better. General ranges only apply to certain ages, and advice can take into account how active you already are. Your weight is never judged.",
        "age": "Age", "weight": "Weight (kg)", "activity": "Days you exercise in a usual week", "not_said": "Prefer not to say",
        "about_save": "Save", "about_saved": "Saved.",
        "tab_file": "Upload a file", "tab_form": "Fill in a night",
        "upload": "File from your watch or health app", "upload_help": "CSV, TXT, TSV, JSON, Apple Health XML, or the whole export as a ZIP.",
        "upload_note": "It needs to say when you fell asleep and woke up. Time awake and sleep stages are used if they're there. A date on its own is read as the morning you woke up.",
        "found": "Found {count} night(s), {span}.", "found_none": "I couldn't use any night in this file.", "replaces": "{count} of them will replace nights you already have.",
        "trimmed": "Only the newest {count} nights fit.", "look": "Check that these look right, then add them.", "add": "Add {count} night(s)", "added": "Added {count} night(s), {span}.",
        "try": "No file at hand? Try a made-up one", "try_note": "Two weeks of invented nights, laid out like a watch export. Download it, then upload it above.", "try_download": "Download sample file",
        "backup": "Back up or delete", "download": "Download my records (CSV)",
        "download_note": "To restore it later, upload the file at the top of this page.", "skipped": "Left out {count} row(s) I couldn't use:", "row": "Row {line}: {reason}",
        "keep": "Remember my records in this browser", "keep_help": "Turn this off on a shared computer. Your records are then gone once you close or refresh the page.",
        "confirm": "Yes, delete all my records", "clear": "Delete everything", "cleared": "All your records are deleted.",
        "samples": "Sample profiles (view only)", "sample": "Profile", "sample_note": "These are made-up people for trying out the app.",
        "columns": ["Woke up on", "Fell asleep", "Woke up", "Total sleep", "Awakenings", "Minutes awake", "Deep (min)", "Light (min)", "REM (min)"],
        "unreadable": "The sample records can't be read right now.",
    },
    "中文": {
        "title": "我的睡眠记录",
        "intro": "上传手表或健康 App 导出的文件，或者自己一晚一晚地填。存好后直接去问助手，它会按这里保存的记录来回答。",
        "privacy": "上传的文件由服务器处理。提问时，相关睡眠记录和个人情况可能会发送给 AI 服务。",
        "storage": "你可以在“备份或删除”中设置是否让浏览器记住记录。",
        "not_logged": "共享模式不会在浏览器保存记录。如需保留睡眠记录，离开前请下载 CSV。",
        "logged": "当前没有开启分享模式，提问内容和用到的记录也会写入应用的 artifacts 文件夹。",
        "preview": "请只填写或上传虚构的数据，不要使用真实的个人信息或健康信息。",
        "form": "添加或修改一晚", "day": "醒来的日期",
        "day_help": "一晚睡眠算在醒来的那天。昨晚的睡眠请选今天。",
        "asleep": "几点睡着", "awake": "几点醒来", "times": "24小时制，按柏林时间。",
        "awakenings": "夜里醒了几次", "unknown_help": "不清楚就留空。", "awake_min": "夜里共清醒多少分钟",
        "stages": "**睡眠阶段（选填）**：如果手表上有，两项都填上，浅睡会用剩下的时间算出来。",
        "deep": "深睡（分钟）", "rem": "REM（分钟）",
        "save": "保存这一晚", "update": "保存修改", "delete": "删除这一晚", "exists": "这一晚已经有记录了，改好后保存就行。",
        "saved": "已保存：{day}醒来的那晚，睡了{length}。", "deleted": "已删除{day}醒来的那晚。", "ask": "去问问我的睡眠",
        "list": "已填写的记录", "empty": "还没有记录。在上面添加后，就会显示在这里。",
        "about": "关于你（选填）", "about_note": "填了以后，回答会更贴合你：一般范围只适用于特定年龄，给建议时也会考虑你平时的运动情况。体重不会被评价。",
        "age": "年龄", "weight": "体重（公斤）", "activity": "平时每周运动几天", "not_said": "不想说",
        "about_save": "保存", "about_saved": "已保存。",
        "tab_file": "上传文件", "tab_form": "自己填写",
        "upload": "手表或健康 App 导出的文件", "upload_help": "支持 CSV、TXT、TSV、JSON、Apple 健康 XML，也可以直接传整个导出的 ZIP。",
        "upload_note": "文件里要有睡着和醒来的时间。清醒时长和睡眠阶段有就会用上。单独的日期会当作醒来那天。",
        "found": "找到{count}晚，{span}。", "found_none": "这个文件里没有能用的记录。", "replaces": "其中{count}晚会替换你已有的记录。",
        "trimmed": "只能放下最近的{count}晚。", "look": "看一下对不对，没问题就添加。", "add": "添加{count}晚", "added": "已添加{count}晚，{span}。",
        "try": "手边没有文件？用虚构的试试", "try_note": "两周虚构的睡眠，格式和手表导出的差不多。先下载，再在上面上传。", "try_download": "下载示例文件",
        "backup": "备份或删除", "download": "下载我的记录（CSV）",
        "download_note": "以后想恢复，在页面上方上传这个文件就行。", "skipped": "有{count}行用不了，没有算进来：", "row": "第{line}行：{reason}",
        "keep": "在这个浏览器里记住我的记录", "keep_help": "用公共电脑时请关掉。关掉后，关闭或刷新页面记录就没有了。",
        "confirm": "确认删除我的全部记录", "clear": "全部删除", "cleared": "你的记录已全部删除。",
        "samples": "示例档案（只能查看）", "sample": "档案", "sample_note": "这些是虚构的人，供试用时参考。",
        "columns": ["醒来日期", "睡着", "醒来", "总睡眠", "夜醒次数", "清醒（分钟）", "深睡（分钟）", "浅睡（分钟）", "REM（分钟）"],
        "unreadable": "示例记录暂时读不出来。",
    },
}

ERRORS = {
    "missing_times": ("Enter both times, as hours and minutes.", "请把睡着和醒来的时间都填上（时:分）。"),
    "bad_date": ("The date needs to look like 2026-12-10.", "日期请写成 2026-12-10 这样的格式。"),
    "future_date": ("That date hasn't happened yet.", "这个日期还没到。"),
    "too_long": ("That comes to more than 16 hours, or no time at all. Check the two times; 11 at night is 23:00.", "算下来超过16小时，或者时长为零。请检查两个时间，晚上11点是 23:00。"),
    "awakenings_mismatch": ("The number of times you woke and the minutes awake don't fit together. Fill in both, with at least a minute for each time, or leave both at 0.", "夜醒次数和清醒分钟数对不上。两项都要填，每次至少1分钟；没有醒过就都填0。"),
    "awake_too_long": ("The time awake is as long as the whole night.", "清醒的时间跟整晚一样长了。"),
    "stages_incomplete": ("Enter both deep and REM sleep, or leave both empty.", "深睡和 REM 要么都填，要么都留空。"),
    "stages_too_long": ("Deep and REM sleep add up to more than the time you slept.", "深睡和 REM 加起来比总睡眠时间还长。"),
    "bad_number": ("Use whole numbers of 0 or more.", "请填0或以上的整数。"),
    "bad_age": ("Enter an age from 18 to 100.", "请填18到100之间的年龄。"),
    "clock_change": ("That time doesn't exist: the clocks went forward that night.", "这个时间不存在：那晚正好调成夏令时。"),
    "too_many": ("You've reached the limit of 400 nights.", "最多只能保存400晚。"),
    "file_too_large": ("That file is too large.", "文件太大了。"),
    "file_columns": ("I couldn't find when you fell asleep and woke up in this file. It needs a date and those two times for each night, for example 2026-12-10, 23:15, 07:05.", "这个文件里没找到睡着和醒来的时间。每晚要有日期和这两个时间，例如 2026-12-10, 23:15, 07:05。"),
    "file_unreadable": ("That file can't be opened. It may be damaged, or not be the type its name says.", "这个文件打不开，可能已损坏，或者实际类型和文件名不符。"),
    "bad_weight": ("Enter a weight from 30 to 300 kg.", "请填30到300公斤之间的体重。"),
    "bad_activity": ("Pick one of the options.", "请从选项里选一个。"),
    "ambiguous_date": ("I can't tell the day from the month here. Dates like 2026-11-05 work.", "分不清哪个是日、哪个是月，请用 2026-11-05 这样的日期。"),
    "times_disagree": ("The sleep time doesn't fit between falling asleep and waking up.", "睡眠时长和睡着、醒来的时间对不上。"),
    "no_sleep_in_file": ("There's no sleep in this file.", "这个文件里没有睡眠记录。"),
    "only_time_in_bed": ("This file only says when you were in bed, not when you slept.", "这个文件里只有在床上的时间，没有睡着的时间。"),
}

# What a file left open, said before anything is saved.
NOTES = {
    "shorter_left_out": ("{n} shorter sleep(s), such as naps, left out. Each day keeps its main sleep.", "有{n}段较短的睡眠（比如小睡）没有算进来，每天只保留主要的那次。"),
    "no_awake": ("{n} night(s) don't say how long you were awake, so all the time from falling asleep to waking counts as sleep.", "有{n}晚没写清醒了多久，所以从睡着到醒来都算作睡眠。"),
    "no_awakenings": ("{n} night(s) don't say how often you woke.", "有{n}晚没写醒了几次。"),
    "no_stages": ("{n} night(s) have no sleep stages.", "有{n}晚没有睡眠阶段。"),
    "in_bed": ("{n} night(s) give bedtimes, which may be earlier than when you fell asleep.", "有{n}晚写的是上床时间，可能比真正睡着要早。"),
}


# The same problems, worded for a row in a file instead of a form.
ROW_ERRORS = {
    "missing_times": ("No readable time for falling asleep or waking up.", "没有读到睡着或醒来的时间。"),
    "bad_number": ("One of the numbers can't be read.", "有数字读不出来。"),
    "bad_date": ("The date can't be read.", "日期读不出来。"),
    "too_long": ("It comes to more than 16 hours, or no time at all.", "算下来超过16小时，或者时长为零。"),
}


def error_text(code, zh):
    return ERRORS[code][1 if zh else 0]


def _table(records, text, zh):
    rows = []
    for record in sorted(records, key=lambda r: r.record_date, reverse=True):
        if not record.sleep_valid:
            rows.append([record.record_date.isoformat()] + ["–"] * 8)
            continue
        values = form_values(record)
        rows.append([record.record_date.isoformat(), f"{values['fell_asleep']:%H:%M}", f"{values['woke_up']:%H:%M}",
                     sleep_length(record.sleep_min, "Chinese" if zh else "English"), *("–" if value is None else str(value) for value in (
                         record.night_awakenings, record.awake_min, record.deep_sleep_min, record.light_sleep_min, record.rem_sleep_min))])
    st.dataframe(pd.DataFrame(rows, columns=text["columns"]), hide_index=True, width="stretch")


def _done(view, message, *, day=None, kind="success"):
    """Refresh everything that reads the records, then redraw the page."""
    view.records_changed(day)
    st.session_state["sync_controls"] = True
    st.session_state["records_message"] = (kind, message)
    st.rerun()


def _open_chat():
    st.session_state["view_mode"] = "chat"


def _entry_form(view, text, zh):
    own, today = view.own, berlin_today()
    with st.container():
        day = st.date_input(text["day"], value=today, min_value=today - timedelta(days=730), max_value=today,
                            format="YYYY-MM-DD", help=text["day_help"], key="entry_day")
        if day is None:
            return
        saved = own.get(day)
        values = form_values(saved) if saved else {}
        if saved:
            st.caption(text["exists"])
        # A new key per date and per saved version loads that night's values.
        key = f"{day.isoformat()}_{hash(saved)}"
        with st.form(f"entry_{key}", border=False):
            left, right = st.columns(2)
            asleep = left.time_input(text["asleep"], value=values.get("fell_asleep"), step=300, key=f"entry_asleep_{key}")
            woke = right.time_input(text["awake"], value=values.get("woke_up"), step=300, key=f"entry_woke_{key}")
            st.caption(text["times"])
            left, right = st.columns(2)
            awakenings = left.number_input(text["awakenings"], min_value=0, max_value=50, value=values.get("awakenings", 0), step=1, help=text["unknown_help"], key=f"entry_awakenings_{key}")
            awake_min = right.number_input(text["awake_min"], min_value=0, max_value=900, value=values.get("awake_min", 0), step=1, help=text["unknown_help"], key=f"entry_awake_{key}")
            st.markdown(text["stages"])
            left, right = st.columns(2)
            deep = left.number_input(text["deep"], min_value=0, max_value=900, value=values.get("deep_min"), step=1, key=f"entry_deep_{key}")
            rem = right.number_input(text["rem"], min_value=0, max_value=900, value=values.get("rem_min"), step=1, key=f"entry_rem_{key}")
            submitted = st.form_submit_button(text["update" if saved else "save"], key="save_entry", type="primary")
        label = friendly_date(day.isoformat(), "Chinese" if zh else "English")
        if submitted:
            try:
                record = build_record(day, asleep, woke, awakenings, awake_min, deep, rem, today=today)
                own.save(record)
            except EntryError as exc:
                st.error(error_text(exc.code, zh))
            else:
                _done(view, text["saved"].format(day=label, length=sleep_length(record.sleep_min, "Chinese" if zh else "English")), day=day)
        if saved and st.button(text["delete"], key="delete_entry"):
            own.delete(day)
            _done(view, text["deleted"].format(day=label), day=day)


def _about_form(view, text, zh):
    own = view.own
    options = [None, *ACTIVITY]
    st.subheader(text["about"])
    st.caption(text["about_note"])
    with st.form("about_form", border=False):
        key = "_".join(map(str, (own.age, own.weight_kg, own.activity)))
        left, middle, right = st.columns([1, 1, 2])
        age = left.number_input(text["age"], min_value=AGES[0], max_value=AGES[1], value=own.age, step=1, key=f"about_age_{key}")
        weight = middle.number_input(text["weight"], min_value=float(WEIGHTS[0]), max_value=float(WEIGHTS[1]), value=own.weight_kg, step=0.5, format="%.1f", key=f"about_weight_{key}")
        activity = right.selectbox(text["activity"], options, index=options.index(own.activity), key=f"about_activity_{key}",
                                   format_func=lambda item: text["not_said"] if item is None else (ACTIVITY_TEXT[item][1] if zh else ACTIVITY_TEXT[item][0].capitalize()))
        if st.form_submit_button(text["about_save"], key="save_about"):
            own.set_age(age)
            own.set_weight(weight)
            own.set_activity(activity)
            _done(view, text["about_saved"])


def _problem_list(problems, text, zh):
    lines = [text["skipped"].format(count=len(problems)), ""]
    lines += ["- " + text["row"].format(line=line, reason=ROW_ERRORS.get(code, ERRORS[code])[zh]) for line, code in problems[:5]]
    return "\n".join(lines + (["- …"] if len(problems) > 5 else []))


def _read_once(upload):
    """Read an uploaded file a single time, however often the page is redrawn."""
    content = upload.getvalue()
    key = (hashlib.sha256(content).hexdigest(), upload.name, berlin_today())
    saved = st.session_state.get("import_found")
    if saved is None or saved[0] != key:
        try:
            found = read_file(upload.name, content, today=berlin_today())
        except EntryError as exc:
            found = exc.code
        st.session_state["import_found"] = saved = (key, found)
    return saved[1]


def _upload(view, text, zh):
    """Choose a file, see what was found in it, then add it."""
    own, language = view.own, "Chinese" if zh else "English"
    round_number = st.session_state.setdefault("import_round", 0)  # A new key empties the uploader.
    upload = st.file_uploader(text["upload"], type=list(FILE_TYPES), help=text["upload_help"], key=f"import_file_{round_number}")
    if upload is None:
        st.session_state.pop("import_found", None)
        st.caption(text["upload_note"])
        with st.expander(text["try"]):
            st.caption(text["try_note"])
            st.download_button(text["try_download"], sample_file(berlin_today()).encode("utf-8"), file_name="sample-watch-export.csv", mime="text/csv", key="sample_file")
        return
    found = _read_once(upload)
    if isinstance(found, str):
        st.error(error_text(found, zh))
        return
    if not found.records:
        st.error(text["found_none"])
        st.markdown(_problem_list(found.problems, text, zh))
        return
    # Newest first: new nights only fill the room that is left.
    room, chosen = MAX_NIGHTS - len(own), []
    for record in reversed(found.records):
        new = own.get(record.record_date) is None
        if not new or room > 0:
            chosen.append(record)
            room -= new
    if not chosen:
        st.error(error_text("too_many", zh))
        return
    span = friendly_range(chosen[-1].record_date.isoformat(), chosen[0].record_date.isoformat(), language)
    replaced = sum(own.get(record.record_date) is not None for record in chosen)
    lines = [text["found"].format(count=len(chosen), span=span)]
    lines += [text["replaces"].format(count=replaced)] if replaced else []
    lines += [text["trimmed"].format(count=len(chosen))] if len(chosen) < len(found.records) else []
    st.markdown(f"**{lines[0]}** " + ("" if zh else " ").join(lines[1:]))
    for code, words in NOTES.items():
        if found.notes.get(code):
            st.caption(words[zh].format(n=found.notes[code]))
    if found.problems:
        st.warning(_problem_list(found.problems, text, zh))
    st.caption(text["look"])
    _table(chosen, text, zh)
    if st.button(text["add"].format(count=len(chosen)), key="import_records", type="primary"):
        own.add_all(chosen)
        st.session_state["import_round"] = round_number + 1
        st.session_state.pop("import_found", None)
        _done(view, text["added"].format(count=len(chosen), span=span), day=own.dates[-1])


def _change_storage():
    # Streamlit invokes callbacks before the browser sync at the start of a rerun.
    st.session_state["keep_in_browser"] = st.session_state["keep_toggle"]


def _backup(view, text, zh, shared):
    own = view.own
    with st.expander(text["backup"]):
        if not shared:
            st.toggle(text["keep"], value=st.session_state.get("keep_in_browser", True),
                      help=text["keep_help"], key="keep_toggle", on_change=_change_storage)
        if own:
            st.download_button(text["download"], own.to_csv().encode("utf-8-sig"), file_name="my-sleep-records.csv", mime="text/csv")
            st.caption(text["download_note"])
        if own or own.about:
            sure = st.checkbox(text["confirm"], key="confirm_clear")
            if st.button(text["clear"], key="clear_records", disabled=not sure):
                own.clear()
                _done(view, text["cleared"])


def render(view, language, *, shared=False):
    text, zh = TEXT[language], language == "中文"
    st.title(text["title"])
    st.write(text["intro"])
    if shared:
        st.warning(text["preview"])
    message = st.session_state.pop("records_message", None)
    if message:
        kind, words = message
        (st.warning if kind == "warning" else st.success)(words)
    if view.own:
        st.button(text["ask"], key="open_chat", on_click=_open_chat)
    with st.container(border=True):
        upload, form = st.tabs([text["tab_file"], text["tab_form"]])
        with upload:
            _upload(view, text, zh)
        with form:
            _entry_form(view, text, zh)
    st.subheader(text["list"])
    if view.own:
        _table(view.own.records, text, zh)
    else:
        st.info(text["empty"])
    _about_form(view, text, zh)
    _backup(view, text, zh, shared)
    notes = ["privacy", "not_logged"] if shared else ["privacy", "storage", "logged"]
    st.caption(("" if zh else " ").join(text[key] for key in notes))
    with st.expander(text["samples"]):
        st.caption(text["sample_note"])
        profile = st.selectbox(text["sample"], PROFILE_IDS, key="sample_profile")
        try:
            _table([r for r in current_dataset().records if r.profile_id == profile], text, zh)
        except (DataQualityError, OSError):
            st.info(text["unreadable"])
