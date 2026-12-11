"""The "My records" page: fill in, correct, back up and delete your own nights."""

from datetime import timedelta

import pandas as pd
import streamlit as st

from sleeplens.analysis import berlin_today, current_dataset
from sleeplens.data import PROFILE_IDS, DataQualityError
from sleeplens.own_records import AGES, EntryError, build_record, form_values
from sleeplens.presentation import friendly_date, sleep_length


TEXT = {
    "English": {
        "title": "My sleep records",
        "intro": "Fill in your own nights here, then ask the assistant about them. It answers from whatever is saved on this page.",
        "privacy": "Your records are kept in this browser. When you ask a question, the records it needs are sent to the AI service that writes the answer.",
        "not_logged": "They aren't saved on the server.",
        "logged": "Sharing mode is off, so questions and the records used to answer them are also logged in the app's artifacts folder.",
        "preview": "This is a shared preview, so please enter made-up nights only, not real health information.",
        "form": "Add or change a night", "day": "Date you woke up",
        "day_help": "A night belongs to the morning it ended. Last night's sleep goes under today.",
        "asleep": "Fell asleep at", "awake": "Woke up at", "times": "24-hour time, Berlin time zone.",
        "awakenings": "Times you woke in the night", "awake_min": "Minutes awake in the night",
        "stages": "**Sleep stages (optional).** If your watch shows them, enter both. Light sleep is worked out as the rest.",
        "deep": "Deep sleep (min)", "rem": "REM sleep (min)",
        "save": "Save night", "update": "Save changes", "delete": "Delete this night", "exists": "You already have this night. Change anything below and save.",
        "saved": "Saved. Night ending {day}: {length} asleep.", "deleted": "Deleted the night ending {day}.", "ask": "Ask about my sleep",
        "list": "Your nights", "empty": "Nothing here yet. Save your first night above and it will show up here.",
        "age": "Your age (optional)", "age_help": "The general sleep advice used here is for ages 18 to 60. Without an age, answers only compare you with your own nights.",
        "age_save": "Save age", "age_saved": "Age saved.",
        "backup": "Back up, import or delete", "download": "Download my records (CSV)",
        "upload": "Import a CSV file", "upload_help": "Needs the columns date, fell_asleep and woke_up, for example 2026-12-10, 23:15, 07:05. A downloaded file works as is. Nights you already have are replaced.",
        "import": "Import", "imported": "Imported {count} night(s).", "skipped": "Skipped {count} row(s):", "row": "Row {line}: {reason}",
        "keep": "Remember my records in this browser", "keep_help": "Turn this off on a shared computer. Your records are then gone once you close or refresh the page.",
        "confirm": "Yes, delete all my records", "clear": "Delete everything", "cleared": "All your records are deleted.",
        "samples": "Sample profiles (view only)", "sample": "Profile", "sample_note": "These are made-up people for trying out the app.",
        "columns": ["Woke up on", "Fell asleep", "Woke up", "Total sleep", "Awakenings", "Minutes awake", "Deep (min)", "Light (min)", "REM (min)"],
        "unreadable": "The sample records can't be read right now.",
    },
    "中文": {
        "title": "我的睡眠记录",
        "intro": "在这里填写自己的睡眠，存好后直接去问助手，它会按这里保存的记录来回答。",
        "privacy": "记录保存在你当前的浏览器里。提问时，回答所需的记录会发送给生成回答的 AI 服务。",
        "not_logged": "服务器上不会保存。",
        "logged": "当前没有开启分享模式，提问内容和用到的记录也会写入应用的 artifacts 文件夹。",
        "preview": "这是共享预览版，请只填写虚构的睡眠，不要填真实的健康信息。",
        "form": "添加或修改一晚", "day": "醒来的日期",
        "day_help": "一晚睡眠算在醒来的那天。昨晚的睡眠请选今天。",
        "asleep": "几点睡着", "awake": "几点醒来", "times": "24小时制，按柏林时间。",
        "awakenings": "夜里醒了几次", "awake_min": "夜里共清醒多少分钟",
        "stages": "**睡眠阶段（选填）**：如果手表上有，两项都填上，浅睡会用剩下的时间算出来。",
        "deep": "深睡（分钟）", "rem": "REM（分钟）",
        "save": "保存这一晚", "update": "保存修改", "delete": "删除这一晚", "exists": "这一晚已经有记录了，改好后保存就行。",
        "saved": "已保存：{day}醒来的那晚，睡了{length}。", "deleted": "已删除{day}醒来的那晚。", "ask": "去问问我的睡眠",
        "list": "已填写的记录", "empty": "还没有记录。在上面保存第一晚后，就会显示在这里。",
        "age": "你的年龄（选填）", "age_help": "这里用到的一般睡眠建议适用于18到60岁。不填年龄的话，只会跟你自己的其他夜晚比较。",
        "age_save": "保存年龄", "age_saved": "年龄已保存。",
        "backup": "备份、导入或删除", "download": "下载我的记录（CSV）",
        "upload": "导入 CSV 文件", "upload_help": "需要 date、fell_asleep、woke_up 三列，例如 2026-12-10、23:15、07:05。之前下载的文件可以直接导入，日期相同的记录会被替换。",
        "import": "导入", "imported": "已导入{count}晚。", "skipped": "有{count}行没有导入：", "row": "第{line}行：{reason}",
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
    "file_columns": ("The file needs the columns date, fell_asleep and woke_up.", "文件里需要有 date、fell_asleep、woke_up 三列。"),
    "file_unreadable": ("That file can't be read as CSV. Save it as a UTF-8 CSV and try again.", "这个文件读不出来，请存成 UTF-8 编码的 CSV 再试。"),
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
    with st.container(border=True):
        st.subheader(text["form"])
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
            awakenings = left.number_input(text["awakenings"], min_value=0, max_value=50, value=values.get("awakenings", 0), step=1, key=f"entry_awakenings_{key}")
            awake_min = right.number_input(text["awake_min"], min_value=0, max_value=900, value=values.get("awake_min", 0), step=1, key=f"entry_awake_{key}")
            st.markdown(text["stages"])
            left, right = st.columns(2)
            deep = left.number_input(text["deep"], min_value=0, max_value=900, value=values.get("deep_min"), step=1, key=f"entry_deep_{key}")
            rem = right.number_input(text["rem"], min_value=0, max_value=900, value=values.get("rem_min"), step=1, key=f"entry_rem_{key}")
            submitted = st.form_submit_button(text["update" if saved else "save"], key="save_entry", type="primary")
        label = friendly_date(day.isoformat(), "Chinese" if zh else "English")
        if submitted:
            try:
                record = build_record(day, asleep, woke, awakenings or 0, awake_min or 0, deep, rem, today=today)
                own.save(record)
            except EntryError as exc:
                st.error(error_text(exc.code, zh))
            else:
                _done(view, text["saved"].format(day=label, length=sleep_length(record.sleep_min, "Chinese" if zh else "English")), day=day)
        if saved and st.button(text["delete"], key="delete_entry"):
            own.delete(day)
            _done(view, text["deleted"].format(day=label), day=day)


def _age_form(view, text, zh):
    with st.form("age_form", border=False):
        left, right = st.columns([2, 1], vertical_alignment="bottom")
        age = left.number_input(text["age"], min_value=AGES[0], max_value=AGES[1], value=view.own.age, step=1, help=text["age_help"], key=f"entry_age_{view.own.age}")
        if right.form_submit_button(text["age_save"], key="save_age", width="stretch"):
            view.own.set_age(age)
            _done(view, text["age_saved"])


def _backup(view, text, zh):
    own = view.own
    with st.expander(text["backup"]):
        keep = st.toggle(text["keep"], value=st.session_state.get("keep_in_browser", True), help=text["keep_help"], key="keep_toggle")
        st.session_state["keep_in_browser"] = keep  # Outlives the toggle when another page is open.
        if own:
            st.download_button(text["download"], own.to_csv().encode("utf-8-sig"), file_name="my-sleep-records.csv", mime="text/csv")
        with st.form("import_form", clear_on_submit=True, border=False):
            upload = st.file_uploader(text["upload"], type=["csv"], help=text["upload_help"], key="import_file")
            submitted = st.form_submit_button(text["import"], key="import_records")
        if submitted and upload is not None:
            try:
                count, problems = own.import_csv(upload.getvalue(), today=berlin_today())
            except EntryError as exc:
                st.error(error_text(exc.code, zh))
            else:
                lines = [text["imported"].format(count=count)]
                if problems:
                    lines.append(text["skipped"].format(count=len(problems)))
                    lines += ["- " + text["row"].format(line=line, reason=error_text(code, zh)) for line, code in problems[:10]]
                    lines += ["- …"] if len(problems) > 10 else []
                _done(view, "\n\n".join(lines[:2]) + ("\n\n" + "\n".join(lines[2:]) if lines[2:] else ""),
                      day=own.dates[-1] if count else None, kind="warning" if problems else "success")
        if own or own.age is not None:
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
    _entry_form(view, text, zh)
    st.subheader(text["list"])
    if view.own:
        _table(view.own.records, text, zh)
    else:
        st.info(text["empty"])
    _age_form(view, text, zh)
    _backup(view, text, zh)
    st.caption(text["privacy"] + ("" if zh else " ") + text["not_logged" if shared else "logged"])
    with st.expander(text["samples"]):
        st.caption(text["sample_note"])
        profile = st.selectbox(text["sample"], PROFILE_IDS, key="sample_profile")
        try:
            _table([r for r in current_dataset().records if r.profile_id == profile], text, zh)
        except (DataQualityError, OSError):
            st.info(text["unreadable"])
