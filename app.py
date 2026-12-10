"""SENTINEL: Drone Security Analyst Agent dashboard.

Reads the frame index built by `python -m agent.build_index` (data/index.db).
"""

from __future__ import annotations

import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import yaml

import ui
from agent.index import Index
from agent.qa import answer
from agent.simulator import PROPERTY, ZONES

ROOT = Path(__file__).parent
DB = ROOT / "data" / "index.db"
DAY_NAMES = {"2026-12-10": "Thu 10 Dec · incident day", "2026-12-11": "Fri 11 Dec · held-out day"}
KNOWN = yaml.safe_load((ROOT / "config" / "known_entities.yaml").read_text())["known_entities"]

st.set_page_config(page_title="SENTINEL · Drone Security Analyst", page_icon="🛰️", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(ui.CSS, unsafe_allow_html=True)

_THEME = lambda: {"config": {
    "background": "transparent", "view": {"stroke": "transparent"},
    "axis": {"labelColor": "#8B95AB", "titleColor": "#8B95AB", "gridColor": "#1A2540", "domainColor": "#1E2A40",
             "tickColor": "#1E2A40", "labelFont": "Inter", "titleFont": "Inter"},
    "legend": {"labelColor": "#C8D0E0", "titleColor": "#8B95AB", "labelFont": "Inter", "titleFont": "Inter"},
    "title": {"color": "#E7EBF3", "font": "Inter"}}}
if hasattr(alt, "theme"):
    alt.theme.register("sentinel", enable=True)(_THEME)
else:
    alt.themes.register("sentinel", _THEME)
    alt.themes.enable("sentinel")


@st.cache_resource
def _get_index(mtime: float) -> Index:
    if not DB.exists():
        from agent import build_index
        build_index.main()
    return Index(DB)


def get_index() -> Index:
    """Re-open the index when data/index.db is replaced by a new upload."""
    return _get_index(DB.stat().st_mtime if DB.exists() else 0.0)


@st.cache_data
def _load_json(rel: str, mtime: float):
    p = ROOT / rel
    return json.loads(p.read_text()) if p.exists() else None


def load_json(rel: str):
    """Cached read that refreshes whenever the file changes (the mtime is part of the cache key)."""
    p = ROOT / rel
    return _load_json(rel, p.stat().st_mtime if p.exists() else 0.0)


idx = get_index()


def panel(key: str, title: str, hint: str = ""):
    """A styled panel that can hold any Streamlit element (charts, widgets) as well as HTML."""
    box = st.container(border=True, key=f"p_{key}")
    box.markdown(f'<h3>{title} <span class="hint">{ui.esc(hint)}</span></h3>', unsafe_allow_html=True)
    return box


def zl(z: str | None) -> str:
    return ZONES[z]["label"] if z in ZONES else "dock"


def day_label(d: str) -> str:
    return DAY_NAMES.get(d, f"{pd.Timestamp(d):%a %d %b} · normal day")


def current_day() -> str:
    days = idx.days()
    if "day" not in st.session_state:
        st.session_state.day = "2026-12-10"
    return st.session_state.day if st.session_state.day in days else days[-1]


def brand_bar(title: str, subtitle: str) -> str:
    """The header strip shown at the top of every page, with the day picker beside it."""
    day = current_day()
    s, al = idx.stats(day), idx.alerts(day)
    worst = max((a["level"] for a in al), key=["Medium", "High", "Critical"].index, default=None)
    status = (f'<span class="chip"><span class="dot" style="background:{ui.LEVEL_COLOUR[worst]}"></span>'
              f'{len(al)} alerts · highest {worst}</span>' if worst else
              '<span class="chip"><span class="dot" style="background:#34D399"></span>All clear</span>')
    left, right = st.columns([4, 1.25], vertical_alignment="center")
    with left:
        st.markdown(f"""
<div class="brand"><div class="logo"><div class="mark">🛰️</div>
<div><div class="name">SENTINEL</div><div class="sub">{ui.esc(title)} · {ui.esc(subtitle)}</div></div></div>
<div class="chips"><span class="chip"><span class="dot live" style="background:#34D399"></span>DRN-01 · docked drone</span>
<span class="chip">📍 {ui.esc(PROPERTY['site_name'])}</span>{status}
<span class="chip">{s['frames']:,} frames analysed</span></div></div>""", unsafe_allow_html=True)
    with right:
        days = idx.days()
        st.selectbox("Day", days, key="day", format_func=day_label)
    return day


# =========================================================================== pages
def page_overview() -> None:
    day = brand_bar("Command centre", "what happened, what needs attention")
    s, alerts = idx.stats(day), idx.alerts(day)
    lv = s["levels"]
    frames = idx.frames(day)
    tele = idx._q("SELECT * FROM frames WHERE day=? ORDER BY ts", (day,))
    bats = [f["battery_pct"] for f in frames if f["battery_pct"] is not None]
    rtd = sum(1 for f in frames if f["mode"] == "RTD")
    docked_min = 5 * sum(1 for r in tele if r["mode"] == "DOCKED")
    worst = max((a["level"] for a in alerts), key=["Medium", "High", "Critical"].index, default=None)

    c = st.columns(4)
    if worst:
        c[0].markdown(ui.tile("Threat level", worst, f"{len(alerts)} open alerts today", "🛡️",
                              glow=ui.LEVEL_COLOUR[worst], colour=ui.LEVEL_COLOUR[worst]), unsafe_allow_html=True)
    else:
        c[0].markdown(ui.tile("Threat level", "Clear", "No alerts: routine day", "🛡️", glow="#34D399",
                              colour="#34D399"), unsafe_allow_html=True)
    c[1].markdown(ui.tile("Alerts", s["alerts"],
                          f'<span style="color:{ui.LEVEL_COLOUR["Critical"]}">{lv.get("Critical", 0)} critical</span> · '
                          f'<span style="color:{ui.LEVEL_COLOUR["High"]}">{lv.get("High", 0)} high</span> · '
                          f'<span style="color:{ui.LEVEL_COLOUR["Medium"]}">{lv.get("Medium", 0)} medium</span>', "🚨"),
                  unsafe_allow_html=True)
    c[2].markdown(ui.tile("Objects tracked", s["entities"], f"{s['frames_with_objects']} frames with something in view",
                          "🎯"), unsafe_allow_html=True)
    c[3].markdown(ui.tile("Frames analysed", f"{s['frames']:,}",
                          f"{s['escalated']} sent to Gemini · {s['uncertain']} uncertain", "🎞️"), unsafe_allow_html=True)

    saved = load_json("data/summaries.json") or {}
    by_gemini = day in saved
    summary = saved.get(day) or (
        f"{s['alerts']} alerts across {s['frames']:,} frames. Most serious: "
        f"\"{sorted(alerts, key=lambda a: ['Medium', 'High', 'Critical'].index(a['level']))[-1]['title']}\"."
        if alerts else "A routine day: every sighting matched normal activity or a known entity.")
    hint = ("written by Gemini from the day's alerts and objects · every time and count checked against the index"
            if by_gemini else "one sentence for the shift handover")
    st.markdown(f'<div class="panel" style="margin-top:16px"><h3>🧠 Agent summary <span class="hint">{hint}'
                f'</span></h3><div style="font-size:1.05rem;line-height:1.55">{ui.esc(summary)}</div>'
                f'</div>', unsafe_allow_html=True)

    left, right = st.columns([2.1, 1])
    with left:
        box = panel("activity", "Activity across the day", "frames with each kind of object per 30 min · dashed lines = alerts")
        det = pd.DataFrame(idx.detections(day))
        if not det.empty:
            det["slot"] = pd.to_datetime(det["ts"]).dt.floor("30min")
            agg = det.groupby(["slot", "kind"]).size().reset_index(name="frames")
            d0 = pd.Timestamp(day)
            grid = pd.DataFrame([(d0 + pd.Timedelta(minutes=30 * k), kd) for k in range(48) for kd in agg["kind"].unique()],
                                columns=["slot", "kind"])
            agg = grid.merge(agg, on=["slot", "kind"], how="left").fillna({"frames": 0})
            x = alt.X("slot:T", title=None, axis=alt.Axis(format="%H:%M", tickCount=12),
                      scale=alt.Scale(domain=[d0, d0 + pd.Timedelta(hours=24)]))
            kinds_dom = ["person", "car", "truck", "van", "bike", "animal", "package", "condition"]
            kinds_rng = ["#22D3EE", "#60A5FA", "#A78BFA", "#F472B6", "#34D399", "#FBBF24", "#FB923C", "#FF4D5E"]
            area = alt.Chart(agg).mark_area(interpolate="step-after", opacity=0.85, line={"strokeWidth": 1}).encode(
                x=x, y=alt.Y("frames:Q", title="frames", stack=True),
                color=alt.Color("kind:N", title=None, scale=alt.Scale(domain=kinds_dom, range=kinds_rng),
                                legend=alt.Legend(orient="top", symbolType="square")),
                tooltip=[alt.Tooltip("slot:T", format="%H:%M"), "kind", "frames"])
            layers = area
            if alerts:
                adf = pd.DataFrame([{"slot": pd.Timestamp(a["first_ts"]), "level": a["level"], "title": a["title"]}
                                    for a in alerts])
                marks = alt.Chart(adf).mark_rule(strokeWidth=2, strokeDash=[4, 3]).encode(
                    x=x, stroke=alt.Stroke("level:N", legend=None, scale=alt.Scale(
                        domain=list(ui.LEVEL_COLOUR), range=list(ui.LEVEL_COLOUR.values()))),
                    tooltip=["title", "level", alt.Tooltip("slot:T", format="%H:%M")])
                layers = alt.layer(area, marks).resolve_scale(color="independent")
            box.altair_chart(layers.properties(height=250), width="stretch")
    with right:
        box = panel("health", "Drone health", "from telemetry")
        g1, g2 = box.columns(2)
        g1.markdown(ui.ring(min(bats) if bats else None, "Lowest battery", "#FF4D5E" if bats and min(bats) < 25 else "#34D399",
                            f"{rtd} emergency return{'s' if rtd != 1 else ''}"), unsafe_allow_html=True)
        flying = 100 * (1 - docked_min / 1440)
        g2.markdown(ui.ring(flying, "Time airborne", "#22D3EE", f"~{docked_min // 60} h {docked_min % 60} min docked"),
                    unsafe_allow_html=True)
        lost = sum(1 for f in frames if f["lat"] is None)
        box.markdown(f'<div style="display:flex;justify-content:space-around;margin-top:14px;color:#8B95AB;font-size:0.8rem;text-align:center">'
                     f'<div>Telemetry gaps<br><b style="color:#E7EBF3;font-size:1.15rem">{lost}</b></div>'
                     f'<div>Track-mode frames<br><b style="color:#E7EBF3;font-size:1.15rem">'
                     f'{sum(1 for f in frames if f["mode"] == "TRACK")}</b></div>'
                     f'<div>Zones<br><b style="color:#E7EBF3;font-size:1.15rem">{len(ZONES)}</b></div></div>',
                     unsafe_allow_html=True)

    l2, r2 = st.columns([1.15, 1])
    with l2:
        box = panel("feed", "Alert feed", "open the Alerts page for the evidence")
        if not alerts:
            box.markdown('<div style="color:#34D399;font-weight:600">✔ No alerts. Every sighting matched normal activity '
                         'or a known entity.</div>', unsafe_allow_html=True)
        box.markdown("".join(ui.alert_html(a, expanded=False) for a in alerts), unsafe_allow_html=True)
    with r2:
        logs = idx.logs(day, kinds=["visit_start", "zone_change", "known", "vehicle", "uncertain", "visit_end"])
        tag = {"visit_start": ("SEEN", "#122C44", "#7CC8F8"), "zone_change": ("MOVE", "#1F1B3E", "#B7B4FF"),
               "known": ("KNOWN", "#0F2E22", "#34D399"), "vehicle": ("VEHICLE", "#2A2410", "#FFD583"),
               "uncertain": ("UNSURE", "#2E1A0B", "#FF8A3D"), "visit_end": ("LEFT", "#1A2033", "#8B95AB")}
        rows = "".join(
            f'<div class="row"><span class="tt">{l["ts"][11:16]}</span>'
            f'<span class="tag" style="background:{tag[l["kind"]][1]};color:{tag[l["kind"]][2]}">{tag[l["kind"]][0]}</span>'
            f'<span>{ui.esc(l["text"])} <span style="color:#5D6883">[{l["record_id"]}]</span></span></div>'
            for l in logs[:80])
        box = panel("log", "Agent log", f"{len(logs)} entries")
        box.markdown(f'<div class="log" style="max-height:560px;overflow-y:auto">{rows}</div>', unsafe_allow_html=True)


def page_replay() -> None:
    day = brand_bar("Live replay", "the feed as it arrived, frame by frame")
    recs = idx._q("SELECT record_id, ts, type, mode, zone, lat, lon, battery_pct, description FROM frames "
                  "WHERE day=? ORDER BY ts", (day,))
    dets: dict = {}
    for d in idx._q("SELECT record_id, kind, label FROM detections WHERE day=?", (day,)):
        dets.setdefault(d["record_id"], []).append({"kind": d["kind"], "label": d["label"]})
    lats = [z["lat"] for z in ZONES.values()] + [PROPERTY["dock"]["lat"]]
    lons = [z["lon"] for z in ZONES.values()] + [PROPERTY["dock"]["lon"]]
    to_xy = lambda lat, lon: (95 + (lon - min(lons)) / (max(lons) - min(lons)) * 450,
                              330 - (lat - min(lats)) / (max(lats) - min(lats)) * 250)
    zones = {k: dict(zip(("x", "y"), to_xy(v["lat"], v["lon"])), label=v["label"], restricted=v["restricted"])
             for k, v in ZONES.items()}
    dx, dy = to_xy(PROPERTY["dock"]["lat"], PROPERTY["dock"]["lon"])
    alerts = idx.alerts(day)
    logs = [{"t": l["ts"], "text": l["text"]} for l in idx.logs(day)
            if l["kind"] in ("visit_start", "zone_change", "known", "vehicle", "visit_end", "uncertain")]
    data = {
        "site": PROPERTY["site_name"], "zones": zones, "dock": {"x": dx, "y": dy},
        "records": [{"id": r["record_id"], "t": r["ts"], "type": r["type"], "mode": r["mode"], "zone": r["zone"],
                     "lat": r["lat"], "lon": r["lon"], "bat": r["battery_pct"], "desc": r["description"]} for r in recs],
        "dets": dets, "logs": logs,
        "alerts": [{"id": a["alert_id"], "first": a["first_ts"], "level": a["level"], "title": a["title"],
                    "conf": a["confidence"]} for a in alerts],
        "start": 0,
    }
    st.markdown('<div class="panel" style="padding:10px 14px"><span style="color:#8B95AB;font-size:0.85rem">'
                'Press <b>Play</b>, or click a coloured tick on the timeline to jump to an alert. Zones fade when the '
                'drone hasn\'t looked at them recently: watch everything go dim while it charges at 03:13.</span></div>',
                unsafe_allow_html=True)
    tpl = (ROOT / "assets" / "replay.html").read_text()
    components.html(tpl.replace("__DATA__", json.dumps(data)), height=880, scrolling=False)


def page_alerts() -> None:
    day = brand_bar("Alerts", "evidence, inference, confidence and action")
    alerts = idx.alerts(day)
    st.session_state.setdefault("acked", set())
    f1, f2 = st.columns([3, 1], vertical_alignment="bottom")
    levels = f1.segmented_control("Severity", ["Critical", "High", "Medium"], selection_mode="multi",
                                  default=["Critical", "High", "Medium"])
    sort_new = f2.toggle("Newest first", value=False)
    shown = [a for a in alerts if a["level"] in (levels or [])]
    if sort_new:
        shown = list(reversed(shown))
    if not alerts:
        st.markdown('<div class="panel" style="color:#34D399;font-weight:600">✔ No alerts for this day. Every sighting '
                    'matched normal activity or a known entity.</div>', unsafe_allow_html=True)
    for a in shown:
        key = f"{day}:{a['alert_id']}"
        st.markdown(ui.alert_html(a, acked=key in st.session_state.acked), unsafe_allow_html=True)
        b1, _ = st.columns([1, 6])
        if key not in st.session_state.acked:
            if b1.button("✔ Acknowledge", key=f"ack-{key}"):
                st.session_state.acked.add(key)
                st.rerun()
        else:
            if b1.button("↺ Reopen", key=f"re-{key}"):
                st.session_state.acked.discard(key)
                st.rerun()
    ctx = [a for a in idx.alerts(day, include_info=True) if a["level"] == "Info"]
    notes = idx.logs(day, kinds=["known", "uncertain"])
    with st.expander(f"Context, not alarms · {len(notes)} known-entity / uncertain notes · {len(ctx)} unusual-but-harmless"):
        for l in notes:
            st.markdown(f'<div class="ev"><span class="t">{l["ts"][11:16]}</span>{"✅" if l["kind"] == "known" else "❔"} '
                        f'{ui.esc(l["text"])}</div>', unsafe_allow_html=True)
        for a in ctx:
            st.markdown(f'<div class="ev"><span class="t">{a["first_ts"][11:16]}</span>ℹ {ui.esc(a["title"])}</div>',
                        unsafe_allow_html=True)


def page_frames() -> None:
    day = brand_bar("Frame index", "every frame, stored and searchable")
    presets = {"🛻 All truck events": (["truck"], "00:00", "23:59"), "🧍 People at night": (["person"], "22:00", "05:00"),
               "🚗 All vehicles": (["car", "truck", "van", "bike"], "00:00", "23:59"),
               "🔥 Hazards": (["condition"], "00:00", "23:59"), "↺ Everything": ([], "00:00", "23:59")}
    pick = st.pills("Quick queries", list(presets), selection_mode="single")
    if pick and st.session_state.get("_preset") != pick:
        st.session_state.f_kinds, st.session_state.f_start, st.session_state.f_end = presets[pick]
        st.session_state._preset = pick
    a, b, c, d, e = st.columns([0.8, 0.8, 1.6, 1.1, 1.4])
    start = a.text_input("From", st.session_state.get("f_start", "00:00"))
    end = b.text_input("To", st.session_state.get("f_end", "23:59"))
    kinds = c.multiselect("Objects", list(ui.KIND_ICON), default=st.session_state.get("f_kinds", []),
                          format_func=lambda k: f"{ui.KIND_ICON[k]} {k}")
    zone = d.selectbox("Zone", ["(any)"] + list(ZONES), format_func=lambda z: z if z == "(any)" else zl(z))
    text = e.text_input("Search frame text", "", placeholder="e.g. hoodie, smoke, F150")
    ranges = [(start, end)] if start <= end else [(start, "23:59:59"), ("00:00", end)]
    rows = []
    for s_, e_ in ranges:
        rows += idx.detections(day, kind=kinds or None, start=s_, end=e_, zone=None if zone == "(any)" else zone,
                               text=text or None)
    df = pd.DataFrame(rows)
    m1, m2, m3 = st.columns(3)
    m1.markdown(ui.tile("Matching detections", len(df), "", "🔎"), unsafe_allow_html=True)
    m2.markdown(ui.tile("Distinct frames", df["record_id"].nunique() if not df.empty else 0, "", "🎞️"), unsafe_allow_html=True)
    m3.markdown(ui.tile("Distinct entities", df["entity_id"].nunique() if not df.empty else 0, "", "🎯"), unsafe_allow_html=True)
    st.write("")
    if df.empty:
        st.info("No record matches these filters.")
        return
    df["time"] = df["ts"].str[11:19]
    df["zone"] = df["zone"].map(zl)
    df["object"] = df["kind"].map(lambda k: f"{ui.KIND_ICON.get(k, '')} {k}")
    st.dataframe(df[["record_id", "time", "zone", "object", "label", "action", "confidence", "parser", "entity_id",
                     "description"]], width="stretch", hide_index=True, height=520,
                 column_config={
                     "record_id": st.column_config.TextColumn("Frame"),
                     "confidence": st.column_config.ProgressColumn("Confidence", min_value=0, max_value=1, format="%.1f"),
                     "parser": st.column_config.TextColumn("Read by"),
                     "entity_id": st.column_config.TextColumn("Entity"),
                     "description": st.column_config.TextColumn("Frame text", width="large")})


def page_entities() -> None:
    day = brand_bar("Entities", "the agent's memory of the day")
    ents = idx.entities(day)

    def registered(e: dict) -> str | None:
        attrs = {"colour": e["colour"], "make": e["make"], "model": e["model"], "descriptor": e["descriptor"]}
        for k in KNOWN:
            if k["type"] == e["kind"] and all(attrs.get(f) == v for f, v in k["match"].items()):
                return k["name"]
        return None

    cards = []
    for e in ents:
        reg = registered(e)
        badge = (f'<span class="badge" style="background:#0F2E22;color:#34D399">registered: {ui.esc(reg)}</span>' if reg else
                 '<span class="badge" style="background:#2A1A10;color:#FFB27A">not registered</span>')
        cards.append(f'<div class="ent"><div class="e1"><div class="em">{ui.KIND_ICON.get(e["kind"], "•")}</div>'
                     f'<div><div class="nm">{ui.esc(e["label"])}</div><div class="id">{e["entity_id"]} · {e["kind"]}</div>'
                     f'</div></div><div class="st"><div><b>{e["visits"]}</b>visits</div><div><b>{e["first_seen"][11:16]}'
                     f'</b>first seen</div><div><b>{e["last_seen"][11:16]}</b>last seen</div></div>{badge}</div>')
    st.markdown(f'<div class="panel"><h3>Tracked today <span class="hint">a visit ends only when the drone sees the '
                f'entity is gone, so charging breaks never create fake repeat visits</span></h3>'
                f'<div class="ents">{"".join(cards)}</div></div>', unsafe_allow_html=True)
    rows = []
    for e in ents:
        for v in idx.visits(day, e["entity_id"]):
            rows.append({"entity": f"{ui.KIND_ICON.get(e['kind'], '')} {e['label']}", "kind": e["kind"], "visit": v["n"],
                         "start": pd.Timestamp(v["start"]), "end": pd.Timestamp(v["end_ts"] or v["last_seen"]),
                         "zones": " → ".join(zl(z) for z in v["zones"]), "frames": len(v["frames"])})
    if rows:
        vdf = pd.DataFrame(rows)
        vdf["end"] = vdf.apply(lambda r: max(r["end"], r["start"] + pd.Timedelta(minutes=8)), axis=1)
        d0 = pd.Timestamp(day)
        g = alt.Chart(vdf).mark_bar(cornerRadius=4, height=14).encode(
            x=alt.X("start:T", title=None, axis=alt.Axis(format="%H:%M", tickCount=12),
                    scale=alt.Scale(domain=[d0, d0 + pd.Timedelta(hours=24)])), x2="end:T",
            y=alt.Y("entity:N", title=None, sort=None, axis=alt.Axis(labelLimit=280)),
            color=alt.Color("kind:N", legend=None, scale=alt.Scale(
                domain=["person", "car", "truck", "van", "bike", "animal", "package", "condition"],
                range=["#22D3EE", "#60A5FA", "#A78BFA", "#F472B6", "#34D399", "#FBBF24", "#FB923C", "#FF4D5E"])),
            tooltip=["entity", "visit", alt.Tooltip("start:T", format="%H:%M"), alt.Tooltip("end:T", format="%H:%M"),
                     "zones", "frames"]).properties(height=max(220, 38 * len(ents)))
        panel("timeline", "Visit timeline", "hover a bar for zones and frames").altair_chart(g, width="stretch")


def page_ask() -> None:
    day = brand_bar("Ask the agent", "answers come only from the index and cite frame IDs")
    examples = ["What objects were in the video?", "Show all truck events", "How many times did the blue F150 enter?",
                "What happened between 23:00 and 01:00?", "Any alerts I should worry about?", "Show the guard"]
    pick = st.pills("Try asking", examples, selection_mode="single", key="ask_pill")
    q = st.chat_input("Ask about this day, e.g. 'who was at the main gate at night?'")
    if pick and st.session_state.get("_last_pill") != pick:
        q = q or pick
        st.session_state._last_pill = pick
    st.session_state.setdefault("history", [])
    if q:
        with st.spinner("Searching the index… (asking Gemini if the keyword router can't answer; up to a minute)"):
            try:
                from agent.llm_answer import llm_answer   # Block 10 (optional)
                ans = llm_answer(idx, day, q)
            except Exception:
                ans = answer(idx, day, q)
        st.session_state.history.insert(0, (day, q, ans))
    shown = [h for h in st.session_state.history if h[0] == day][:8]
    if not shown:
        st.markdown('<div class="panel" style="color:#8B95AB">Ask a question or pick one above. If nothing in the index '
                    'matches, the agent says "no record" instead of guessing.</div>', unsafe_allow_html=True)
    for _, hq, ans in shown:
        with st.chat_message("user", avatar="🧑‍💼"):
            st.markdown(hq)
        with st.chat_message("assistant", avatar="🛰️"):
            if getattr(ans, "intent", "") == "llm":       # Gemini prose reads better as text
                st.markdown(ans.text.replace("$", "\\$"))
            else:                                         # router lists keep their aligned columns
                st.code(ans.text, language=None, wrap_lines=True)
            cited = list(dict.fromkeys(ans.frames))
            if getattr(ans, "note", ""):
                st.caption(("✨ " if ans.intent == "llm" else "ℹ️ ") + ans.note)
            if getattr(ans, "intent", "") == "no_record":
                st.caption("No matching record in the index, so no answer was invented.")
            elif cited:
                st.markdown("Evidence: " + "".join(f'<span class="cite">{c}</span>' for c in cited[:18]) +
                            (f' <span style="color:#8B95AB">+{len(cited) - 18} more</span>' if len(cited) > 18 else ""),
                            unsafe_allow_html=True)


def page_how() -> None:
    brand_bar("How it works", "architecture, rules and results")
    st.image(str(ROOT / "assets" / "architecture.svg"), width="stretch")
    st.markdown("""
<div class="panel"><h3>The agent loop, one record at a time</h3>
<ol style="margin:0;padding-left:20px;line-height:1.7">
<li><b>Perception.</b> A rule parser reads every frame (negations, synonyms, make and model). Only clauses it can't
explain go to Gemini, so the LLM is used on a small share of frames and never on routine ones.</li>
<li><b>Memory.</b> The tracker matches detections to entities, counts visits and measures dwell. A visit ends only
when the drone sees the entity is gone.</li>
<li><b>Judgement.</b> Rules R1–R9 raise evidence-graded alerts. Known entities are downgraded only inside their
schedule; "unusual" on its own is context, not an alarm.</li>
<li><b>Index.</b> Everything is written to a SQLite frame index that this dashboard and the question box read.</li>
</ol></div>""", unsafe_allow_html=True)
    cfg = yaml.safe_load((ROOT / "config" / "rules.yaml").read_text())["rules"]
    rules = [("R1", "Person on site at night (22:00–05:00)", "Medium"),
             ("R2", f"Loitering ≥ {cfg['R2_loitering']['min_dwell_min']} min (by day: gate, backyard, fence)", "High / Medium"),
             ("R3", "Unknown vehicle back for a 2nd+ visit", "Medium"),
             ("R4", "Person in backyard or at fence outside 07:00–19:00", "High"),
             ("R5", f"Package or bag unattended ≥ {cfg['R5_unattended_object']['min_minutes']} min", "Medium"),
             ("R6", "Battery < 25%, or telemetry lost on 3 frames", "High"),
             ("R7", "Smoke, fire, or gate left open at night", "Critical"),
             ("R8", "Never seen there at that time on 7 normal days", "Info (context)"),
             ("R9", f"Zones unwatched ≥ {cfg['R9_coverage_gap']['min_unobserved_min']} min at night", "Medium")]
    st.markdown('<div class="panel"><h3>Alert rules <span class="hint">thresholds live in config/rules.yaml</span></h3>'
                + "".join(f'<div class="ev"><span class="t">{r}</span>{ui.esc(w)} <span class="ids">→ {l}</span></div>'
                          for r, w, l in rules) + "</div>", unsafe_allow_html=True)
    res = load_json("data/eval/alert_results.json")
    if res:
        inc, held = res["incident_day"], res["heldout_day"]
        fa = sum(len(v) for v in res["normal_days_false_alarms"].values())
        c = st.columns(3)
        c[0].markdown(ui.tile("Incident day", f"{inc['found']}/{inc['expected']}",
                              f"expected alerts found · {len(inc['extras'])} extra", "🎯", glow="#22D3EE"), unsafe_allow_html=True)
        c[1].markdown(ui.tile("Held-out day", f"{held['found']}/{held['expected']}",
                              f"never tuned on · {len(held['extras'])} extra", "🧪", glow="#A78BFA"), unsafe_allow_html=True)
        c[2].markdown(ui.tile("Normal days", fa, "false alarms across 7 days", "✅", glow="#34D399"), unsafe_allow_html=True)
    summ = ROOT / "data" / "eval" / "perception_summary.md"
    if summ.exists():
        with st.expander("Perception stress test: rules vs rules + Gemini"):
            st.markdown(summ.read_text())


pages = [
    st.Page(page_overview, title="Command centre", icon=":material/space_dashboard:", default=True),
    st.Page(page_replay, title="Live replay", icon=":material/play_circle:", url_path="replay"),
    st.Page(page_alerts, title="Alerts", icon=":material/notifications_active:", url_path="alerts"),
    st.Page(page_frames, title="Frame index", icon=":material/manage_search:", url_path="frames"),
    st.Page(page_entities, title="Entities", icon=":material/hub:", url_path="entities"),
    st.Page(page_ask, title="Ask the agent", icon=":material/forum:", url_path="ask"),
    st.Page(page_how, title="How it works", icon=":material/schema:", url_path="how"),
]
st.navigation(pages, position="top").run()
