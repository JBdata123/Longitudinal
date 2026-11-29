import streamlit as st
import pandas as pd

from splitter import (DEFAULT_RENAMES, DEFAULT_WHITELIST, build_xml, fmt_time, process)

st.set_page_config(page_title="Match XML Splitter", page_icon="⚽", layout="centered")
st.title("⚽ Match XML Splitter")
st.caption("Drop in the raw match XML → get a 1st half and 2nd half XML.")

# ------------------------------------------------------------------ settings (defaults match the example files)
with st.expander("⚙️ Settings (defaults are fine for normal use)"):
    prefix = st.text_input("Output file name prefix", value="OpenField",
                           help="Files are named <prefix>_1st_half.xml and <prefix>_2nd_half.xml")
    min_gap = st.number_input("Minimum half-time gap (seconds)", 10, 600, 40,
                              help="Smallest hole in the possession chain that counts as half-time.")
    wl_text = st.text_area("Codes passed through (one per line, using the NEW names)",
                           "\n".join(DEFAULT_WHITELIST), height=250)
    rn_text = st.text_area("Renames (old => new, one per line)",
                           "\n".join(f"{k} => {v}" for k, v in DEFAULT_RENAMES.items()), height=130)

whitelist = [l.strip() for l in wl_text.splitlines() if l.strip()]
renames = {}
for l in rn_text.splitlines():
    if "=>" in l:
        a, b = l.split("=>", 1)
        renames[a.strip()] = b.strip()

# ------------------------------------------------------------------ upload
up = st.file_uploader("Raw match XML", type=["xml"])
if not up:
    st.stop()

raw = up.getvalue()
try:
    auto = process(raw, whitelist, renames, None, float(min_gap))
    auto_err = None
except Exception as e:  # noqa: BLE001
    auto, auto_err = None, str(e)

# ------------------------------------------------------------------ split choice
st.subheader("Half-time split")
if auto_err:
    st.error(auto_err)
else:
    icon = "✅" if auto.split.confidence == "high" else "⚠️"
    st.write(f"{icon} {auto.split.note}")
    ko_txt = ", ".join(f"{fmt_time(k)}" for k in auto.split.kickoffs) or "none"
    st.caption(f"Kick-offs found at: {ko_txt}  •  Split at **{fmt_time(auto.split.split_time)}** "
               f"({auto.split.split_time:.2f}s)")

options = ["Auto-detect (recommended)", "Pick a kick-off", "Custom time (seconds)"]
mode = st.radio("Split mode", options, horizontal=True, label_visibility="collapsed")
override = None
if mode == options[1]:
    kos = auto.split.kickoffs if auto else []
    if kos:
        pick = st.selectbox("2nd half starts at kick-off", kos, format_func=lambda k: f"{fmt_time(k)}  ({k:.2f}s)")
        override = float(pick)
    else:
        st.warning("No kick-offs found.")
elif mode == options[2]:
    override = st.number_input("2nd half starts at (seconds)", 0.0, value=float(auto.split.split_time) if auto else 0.0)

try:
    res = process(raw, whitelist, renames, override, float(min_gap)) if (override is not None or auto) else None
except Exception as e:  # noqa: BLE001
    st.error(str(e))
    st.stop()
if res is None:
    st.stop()

# ------------------------------------------------------------------ results
c1, c2, c3 = st.columns(3)
c1.metric("1st half instances", len(res.first))
c2.metric("2nd half instances", len(res.second))
c3.metric("Raw instances", res.total_in)

if not res.first or not res.second:
    st.error("One of the halves is empty - check the split point.")
if res.split.confidence == "low" and mode == options[0]:
    st.warning("Low-confidence split - double check the kick-off time above before using these files.")

d1, d2 = st.columns(2)
d1.download_button("⬇️ 1st half XML", build_xml(res.first), f"{prefix}_1st_half.xml", "application/xml",
                   use_container_width=True, disabled=not res.first)
d2.download_button("⬇️ 2nd half XML", build_xml(res.second), f"{prefix}_2nd_half.xml", "application/xml",
                   use_container_width=True, disabled=not res.second)

# ------------------------------------------------------------------ transparency
if res.unknown_new_codes:
    st.warning("These team codes were in the raw file but are **not** on the pass-through list, so they were "
               "dropped. If any should be kept, add them in Settings.")
    st.dataframe(pd.DataFrame(sorted(res.unknown_new_codes.items(), key=lambda x: -x[1]),
                              columns=["Code", "Count"]), hide_index=True, use_container_width=True)

with st.expander("What was filtered out / renamed"):
    st.write(f"Player instances dropped: **{res.dropped_players}**")
    if res.skipped_malformed:
        st.write(f"Malformed instances skipped: **{res.skipped_malformed}**")
    if res.dropped_codes:
        st.dataframe(pd.DataFrame(sorted(res.dropped_codes.items(), key=lambda x: -x[1]),
                                  columns=["Dropped code", "Count"]), hide_index=True, use_container_width=True)
    if res.renamed:
        st.dataframe(pd.DataFrame(sorted(res.renamed.items()), columns=["Renamed", "Count"]),
                     hide_index=True, use_container_width=True)
