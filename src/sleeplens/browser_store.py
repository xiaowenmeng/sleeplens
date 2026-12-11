"""Keep a visitor's own records in their browser, so a refresh doesn't lose them.

The server only holds them in memory for the open page. The script below reads
the saved copy once, then rewrites it whenever the records change.
"""

import streamlit as st


_SCRIPT = """
const KEY = "sleeplens.own_records.v1";
export default function ({ data, setStateValue }) {
  try {
    if (!data.loaded) {
      setStateValue("stored", window.localStorage.getItem(KEY) || "");
    } else if (data.records) {
      window.localStorage.setItem(KEY, data.records);
    } else {
      window.localStorage.removeItem(KEY);
    }
  } catch (error) {
    // Storage is blocked or full: the page still works, it just won't remember.
    if (!data.loaded) setStateValue("stored", "");
  }
}
"""


@st.cache_resource(show_spinner=False)
def _component():
    return st.components.v2.component("sleeplens_browser_store", js=_SCRIPT)


def sync(own, *, today, keep=True):
    """Restore once per visit, then save. Returns True when records were restored."""
    loaded = st.session_state.get("browser_records_loaded", False)
    # The details about you are worth remembering without any nights too.
    records = own.to_json() if loaded and keep and (own or own.about) else ""
    with st.container(key="browser_store"):
        result = _component()(key="own_records_store", data={"loaded": loaded, "records": records},
                              default={"stored": None}, on_stored_change=lambda: None)
    stored = getattr(result, "stored", None)
    if loaded or stored is None:
        return False
    st.session_state["browser_records_loaded"] = True
    own.restore(stored, today=today)
    return True
