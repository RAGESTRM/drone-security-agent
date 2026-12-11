"""ARGUS PANOPTES: Drone Security Analyst Agent dashboard.

Reads the frame index built by `python -m agent.build_index` (data/index.db).
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import yaml

import ui
from agent.index import Index
from agent.qa import answer
from agent.simulator import PROPERTY, ZONES

ROOT = Path(__file__).parent
DB = ROOT / "data" / "index.db"
DAY_NAMES = {"2026-12-10": "Thu 10 Dec · incident day", "2026-12-11": "Fri 11 Dec · held-out day"}
KNOWN = yaml.safe_load((ROOT / "config" / "known_entities.yaml").read_text())["known_entities"]

st.set_page_config(page_title="ARGUS PANOPTES · Drone Security Analyst", page_icon="🛰️", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(ui.CSS, unsafe_allow_html=True)

_THEME = lambda: {"config": {
    "background": "transparent", "view": {"stroke": "transparent"},
    "axis": {"labelColor": "#8B95AB", "titleColor": "#8B95AB", "gridColor": "#1A2540", "domainColor": "#1E2A40",
             "tickColor": "#1E2A40", "labelFont": "Inter", "titleFont": "Inter"},
    "legend": {"labelColor": "#C8D0E0", "titleColor": "#8B95AB", "labelFont": "Inter", "titleFont": "Inter"},
    "title": {"color": "#E7EBF3", "font": "Inter"}}}
if hasattr(alt, "theme"):
    alt.theme.register("argus", enable=True)(_THEME)
else:
    alt.themes.register("argus", _THEME)
    alt.themes.enable("argus")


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
    """The status strip shown at the top of every page, with the day picker beside it."""
    day = current_day()
    s, al = idx.stats(day), idx.alerts(day)
    worst = max((a["level"] for a in al), key=["Medium", "High", "Critical"].index, default=None)
    last = idx._q("SELECT ts FROM frames WHERE day=? ORDER BY ts DESC LIMIT 1", (day,))
    status = (f'<span class="chip"><span class="dot" style="background:{ui.LEVEL_COLOUR[worst]}"></span>'
              f'{len(al)} alerts · max {worst}</span>' if worst else
              '<span class="chip"><span class="dot" style="background:#3DDC84"></span>All clear</span>')
    left, right = st.columns([4, 1.1], vertical_alignment="center")
    with left:
        st.markdown(f"""
<div class="brand"><div class="logo"><div class="mark">◉</div>
<div><div class="name">ARGUS PANOPTES</div><div class="sub">{ui.esc(title)} · {ui.esc(subtitle)}</div></div></div>
<div class="chips"><span class="chip"><span class="dot live" style="background:#3DDC84"></span>DRN-01 · online</span>
<span class="chip">{ui.esc(PROPERTY['site_name'].replace(' (simulated)', ''))} · sim</span>{status}
<span class="chip">{s['frames']:,} frames</span>
<span class="chip">last frame {last[0]['ts'][11:16] if last else '--:--'} IST</span></div></div>""", unsafe_allow_html=True)
    with right:
        days = idx.days()
        st.selectbox("Day", days, key="day", format_func=day_label, label_visibility="collapsed")
    return day


def site_xy(lat: float, lon: float, w: float = 300, h: float = 190, pad: float = 26) -> tuple[float, float]:
    """Map a GPS point onto a small SVG canvas covering the site."""
    lats = [z["lat"] for z in ZONES.values()] + [PROPERTY["dock"]["lat"]]
    lons = [z["lon"] for z in ZONES.values()] + [PROPERTY["dock"]["lon"]]
    return (pad + (lon - min(lons)) / (max(lons) - min(lons)) * (w - 2 * pad),
            h - pad - (lat - min(lats)) / (max(lats) - min(lats)) * (h - 2 * pad))


def site_map(heat: dict | None = None, alert_zones: dict | None = None, focus: str | None = None,
             drone: str | None = None, restricted: bool = True, labels: bool = True, w: int = 300, h: int = 190) -> str:
    """Small tactical map of the site as inline SVG: zones, dock, optional heat, alert markers and drone."""
    out = [f'<svg viewBox="0 0 {w} {h}" width="100%" style="display:block;background:#0B0E11;border:1px solid #2A323B">',
           '<defs><filter id="blur"><feGaussianBlur stdDeviation="9"/></filter></defs>']
    for k in range(0, w, 30):
        out.append(f'<line x1="{k}" y1="0" x2="{k}" y2="{h}" stroke="#151A1F"/>')
    for k in range(0, h, 30):
        out.append(f'<line x1="0" y1="{k}" x2="{w}" y2="{k}" stroke="#151A1F"/>')
    pts = [site_xy(z["lat"], z["lon"], w, h) for z in ZONES.values()]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    out.append(f'<rect x="{min(xs) - 18:.0f}" y="{min(ys) - 18:.0f}" width="{max(xs) - min(xs) + 36:.0f}" '
               f'height="{max(ys) - min(ys) + 36:.0f}" fill="none" stroke="#5AA9FF" stroke-opacity="0.5" stroke-dasharray="4 4"/>')
    if heat:
        top = max(heat.values()) or 1
        for z, n in heat.items():
            if z in ZONES and n:
                x, y = site_xy(ZONES[z]["lat"], ZONES[z]["lon"], w, h)
                f = n / top
                col = "#FF4B4B" if f > 0.66 else "#F2C94C" if f > 0.33 else "#3DDC84"
                out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{12 + 22 * f:.0f}" fill="{col}" opacity="0.55" filter="url(#blur)"/>')
    dx, dy = site_xy(PROPERTY["dock"]["lat"], PROPERTY["dock"]["lon"], w, h)
    out.append(f'<rect x="{dx - 5:.0f}" y="{dy - 5:.0f}" width="10" height="10" fill="none" stroke="#8A949E"/>'
               f'<text x="{dx:.0f}" y="{dy + 17:.0f}" fill="#5C6670" font-size="8" text-anchor="middle" '
               f'font-family="JetBrains Mono">DOCK</text>')
    for key, z in ZONES.items():
        x, y = site_xy(z["lat"], z["lon"], w, h)
        col = "#FF4B4B" if (restricted and z["restricted"]) else "#9AA6B2"
        stroke = "#E6EAEE" if key == focus else col
        out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{6 if key == focus else 4}" fill="#0B0E11" stroke="{stroke}" '
                   f'stroke-width="{2 if key == focus else 1.2}"/>')
        if labels:
            out.append(f'<text x="{x:.0f}" y="{y - 9:.0f}" fill="#7D8791" font-size="8" text-anchor="middle" '
                       f'font-family="JetBrains Mono">{z["label"].upper()}</text>')
        if alert_zones and key in alert_zones:
            c = ui.LEVEL_COLOUR[alert_zones[key]]
            out.append(f'<path d="M{x:.0f},{y - 13:.0f} l7,7 l-7,7 l-7,-7 z" fill="none" stroke="{c}" stroke-width="1.6"/>')
    if drone in ZONES:
        x, y = site_xy(ZONES[drone]["lat"], ZONES[drone]["lon"], w, h)
        out.append(f'<path d="M{x + 14:.0f},{y + 2:.0f} l6,-12 l6,12 l-6,-4 z" fill="#E6EAEE"/>')
    out.append("</svg>")
    return "".join(out)


# =========================================================================== pages
def page_overview() -> None:
    day = brand_bar("Command centre", "what happened, what needs attention")
    s, alerts = idx.stats(day), idx.alerts(day)
    lv = s["levels"]
    rows = idx._q("SELECT * FROM frames WHERE day=? ORDER BY ts", (day,))
    by_id = {r["record_id"]: r for r in rows}
    frames = [r for r in rows if r["type"] == "frame"]
    bats = [f["battery_pct"] for f in frames if f["battery_pct"] is not None]
    worst = max((a["level"] for a in alerts), key=["Medium", "High", "Critical"].index, default=None)
    st.session_state.setdefault("acked", set())

    det = pd.DataFrame(idx.detections(day))
    top_row = st.container(key="cc_top")            # keyed so phones can reorder its columns
    left, mid, right = top_row.columns([1.05, 2.55, 1.2], gap="small")

    # ---- right: alert picker drives the whole page ----
    with right:
        box = panel("alerts", f"Alerts ({len(alerts)})",
                    " · ".join(f"{lv.get(k, 0)} {k.lower()}" for k in ("Critical", "High", "Medium") if lv.get(k)))
        sel = None
        if alerts:
            ids = [a["alert_id"] for a in alerts]
            byid = {a["alert_id"]: a for a in alerts}
            colours = "".join(
                f'div[class*="st-key-pick_{day}"] [role="radiogroup"] > div:nth-child({k + 1})'
                f'{{--c:{ui.LEVEL_COLOUR[a["level"]]}}}' for k, a in enumerate(alerts))
            box.markdown(f"<style>{colours}</style>", unsafe_allow_html=True)
            pick = box.radio("Alert", ids, key=f"pick_{day}", label_visibility="collapsed",
                             index=ids.index(max(alerts, key=lambda a: ["Medium", "High", "Critical"].index(a["level"]))["alert_id"]),
                             format_func=lambda i: ("✔ " if f"{day}:{i}" in st.session_state.acked else "")
                             + byid[i]["title"].rsplit(",", 1)[0],
                             captions=[f"{a['level'].upper()} · {zl(a['zone'])} · {a['first_ts'][11:16]} · "
                                       f"{a['confidence']}" for a in alerts])
            sel = byid[pick]
        else:
            box.markdown('<div class="ok" style="font-size:0.85rem">✔ No alerts. Every sighting matched normal '
                         'activity or a known entity.</div>', unsafe_allow_html=True)

        ents = sorted(idx.entities(day), key=lambda e: -e["visits"])
        sym = {"person": ("◇", "#FF8A3D"), "car": ("□", "#5AA9FF"), "truck": ("□", "#5AA9FF"), "van": ("□", "#5AA9FF"),
               "bike": ("□", "#5AA9FF"), "animal": ("○", "#9AA6B2"), "package": ("△", "#F2C94C"),
               "bag": ("△", "#F2C94C"), "condition": ("△", "#FF4B4B")}
        box = panel("tracks", f"Tracks ({len(ents)})", "objects followed across frames")
        html_rows = ""
        for e in ents[:5]:
            sy, sc = sym.get(e["kind"], ("·", "#9AA6B2"))
            bars = "".join(f'<i class="{"on" if k < min(e["visits"], 4) else ""}" style="height:{5 + 3 * k}px"></i>'
                           for k in range(4))
            html_rows += (f'<div class="trk"><span class="sym" style="color:{sc}">{sy}</span>'
                          f'<div><div class="n">{ui.esc(e["entity_id"])} · {ui.esc(e["label"])}</div>'
                          f'<div class="s">{ui.esc(e["kind"])} · {e["visits"]} visit{"s" if e["visits"] != 1 else ""} · {e["first_seen"][11:16]}–{e["last_seen"][11:16]}</div></div>'
                          f'<span title="{e["visits"]} visit(s)"><span class="bars">{bars}</span></span></div>')
        box.markdown(html_rows or '<div class="s">Nothing tracked.</div>', unsafe_allow_html=True)
        if len(ents) > 5:
            box.page_link(PAGES["entities"], label=f"View all {len(ents)} →")

    # ---- centre: HUD frame viewer ----
    with mid:
        if sel:
            obs = [o for o in sel["observed"] if o["record_id"] in by_id]
        else:
            busy = idx.frames(day, only_busy=True)
            obs = [{"record_id": f["record_id"], "ts": f["ts"], "text": f["description"]} for f in busy[-12:]]
        box = panel("hud", "Frame viewer", (f"{sel['alert_id']} evidence · step through the frames behind this alert"
                                            if sel else "no alerts · latest frames with something in view"))
        rid = obs[-1]["record_id"] if obs else None
        if len(obs) > 1:
            rid = box.select_slider("Evidence frame", [o["record_id"] for o in obs], key=f"step_{day}_{sel['alert_id'] if sel else 'busy'}",
                                    value=obs[0]["record_id"] if sel else obs[-1]["record_id"], label_visibility="collapsed")
        f = by_id.get(rid) if rid else None
        if f:
            dets = idx._q("SELECT kind, label FROM detections WHERE day=? AND record_id=?", (day, rid))
            c = ui.LEVEL_COLOUR[sel["level"]] if sel else "#C9D1D8"
            hh = int(f["ts"][11:13])
            gps = f"{f['lat']:.5f}° N<br>{f['lon']:.5f}° E" if f["lat"] is not None else '<span class="bad">GPS LOST</span>'
            tele = "SENSOR TELEMETRY" if f["type"] == "telemetry" else "EO FRAME (TEXT)"
            chips = "".join(f"<span>{ui.esc(d['kind'])} · {ui.esc(d['label'])}</span>" for d in dets)
            box.markdown(f"""
<div class="hud">{'<div class="night"></div>' if hh >= 19 or hh < 6 else ''}
 <div class="tl">{gps}</div>
 <div class="tabs"><span class="on">{tele}</span><span>{f['type'].upper()}</span></div>
 <div class="tr"><span class="lab">FRAME</span> {rid}<br><span class="lab">T</span> {f['ts'][11:19]} IST</div>
 <div class="scale l"></div><div class="scale r"></div>
 <div class="frame"><i></i><i></i><i></i><i></i></div><div class="xh"></div>
 <div class="desc" style="--c:{c}"><div class="tgt"><span class="cap">{ui.esc(sel['title'].rsplit(',', 1)[0]) if sel else 'observation'}</span>
   {ui.esc(f['description'] or '')}</div><div class="dets">{chips}</div></div>
 <div class="bl"><span class="lab">ZONE</span> {ui.esc(zl(f['zone']).upper())}<br><span class="lab">MODE</span> {ui.esc(f['mode'] or '—')}</div>
 <div class="br"><span class="lab">ALT</span> {f['alt_m'] if f['alt_m'] is not None else '—'} m<br>
   <span class="lab">BAT</span> {f'{f["battery_pct"]:.0f}%' if f['battery_pct'] is not None else '—'}</div>
</div>""", unsafe_allow_html=True)
        else:
            box.markdown('<div class="hud"><div class="desc">No frames to show.</div></div>', unsafe_allow_html=True)

    with mid:
        box = panel("activity", "Sensor activity", "frames with objects per 30 min · ticks = alerts")
        if not det.empty:
            det["slot"] = pd.to_datetime(det["ts"]).dt.floor("30min")
            agg = det.groupby(["slot", "kind"]).size().reset_index(name="frames")
            d0 = pd.Timestamp(day)
            grid = pd.DataFrame([(d0 + pd.Timedelta(minutes=30 * k), kd) for k in range(48) for kd in agg["kind"].unique()],
                                columns=["slot", "kind"])
            agg = grid.merge(agg, on=["slot", "kind"], how="left").fillna({"frames": 0})
            x = alt.X("slot:T", title=None, axis=alt.Axis(format="%H:%M", tickCount=6),
                      scale=alt.Scale(domain=[d0, d0 + pd.Timedelta(hours=24)]))
            kinds_dom = ["person", "car", "truck", "van", "bike", "animal", "package", "condition"]
            kinds_rng = ["#E6EAEE", "#5AA9FF", "#7B8CFF", "#9AA6B2", "#3DDC84", "#6B7680", "#F2C94C", "#FF4B4B"]
            area = alt.Chart(agg).mark_area(interpolate="step-after", opacity=0.75, line={"strokeWidth": 1}).encode(
                x=x, y=alt.Y("frames:Q", title=None, stack=True),
                color=alt.Color("kind:N", title=None, scale=alt.Scale(domain=kinds_dom, range=kinds_rng),
                                legend=alt.Legend(orient="right", symbolType="square", labelFontSize=10)),
                tooltip=[alt.Tooltip("slot:T", format="%H:%M"), "kind", "frames"])
            layers = area
            if alerts:
                adf = pd.DataFrame([{"slot": pd.Timestamp(a["first_ts"]), "level": a["level"], "title": a["title"]}
                                    for a in alerts])
                marks = alt.Chart(adf).mark_rule(strokeWidth=1.5, strokeDash=[3, 3]).encode(
                    x=x, stroke=alt.Stroke("level:N", legend=None, scale=alt.Scale(
                        domain=list(ui.LEVEL_COLOUR), range=list(ui.LEVEL_COLOUR.values()))),
                    tooltip=["title", "level", alt.Tooltip("slot:T", format="%H:%M")])
                layers = alt.layer(area, marks).resolve_scale(color="independent")
            box.altair_chart(layers.properties(height=150), width="stretch")


    # ---- left: drone status, mission, live map ----
    with left:
        last = frames[-1] if frames else {}
        lowest = min(bats) if bats else None
        lost = sum(1 for x in frames if x["lat"] is None)
        docks = len([d for d in idx.docks(day)
                     if d["end"] and (pd.Timestamp(d["end"]) - pd.Timestamp(d["start"])).total_seconds() >= 300])
        box = panel("drone", 'Drone status <span class="stat ok"><span class="dot live" style="display:inline-block;width:7px;'
                    'height:7px;border-radius:50%;background:#3DDC84"></span>ONLINE</span>')
        box.markdown(f"""<table class="kvt">
<tr><td>Platform</td><td>DRN-01 (simulated)</td></tr>
<tr><td>Type</td><td>Docked quadcopter</td></tr>
<tr><td>Battery</td><td><span class="ok">{f'{last.get("battery_pct", 0):.0f}%' if last else '—'}</span>
   <span style="color:#8A949E">· low</span> <span class="{'bad' if lowest is not None and lowest < 25 else ''}">{f'{lowest:.0f}%' if lowest is not None else '—'}</span></td></tr>
<tr><td>Link</td><td class="{'warn' if lost else 'ok'}">{'Good' if not lost else f'{lost} frames lost'}</td></tr>
<tr><td>Altitude</td><td>{last.get('alt_m', '—')} m AGL</td></tr>
<tr><td>Mode</td><td>{ui.esc(last.get('mode', '—'))}</td></tr>
<tr><td>Charges</td><td>{docks} today</td></tr>
<tr><td>Track frames</td><td>{sum(1 for x in frames if x['mode'] == 'TRACK')}</td></tr>
</table>""", unsafe_allow_html=True)
        box = panel("mission", "Mission")
        box.markdown(f'<div style="font-size:0.86rem">Perimeter patrol · {len(ZONES)} zones<br>'
                     f'<span style="color:#8A949E;font-size:0.76rem">1 zone/min · 90 min flight · 25 min charge</span></div>',
                     unsafe_allow_html=True)
        box = panel("map", "Live map", "frame position")
        box.markdown(site_map(focus=f["zone"] if f else None, drone=f["zone"] if f else None,
                              alert_zones={a["zone"]: a["level"] for a in alerts if a["zone"]}, labels=False),
                     unsafe_allow_html=True)

    with left:
        box = panel("actions", "Quick actions")
        if sel:
            key = f"{day}:{sel['alert_id']}"
            if key in st.session_state.acked:
                if box.button("↺  Reopen alert", key=f"qa_re_{key}", width="stretch"):
                    st.session_state.acked.discard(key)
                    st.rerun()
            elif box.button("✔  Acknowledge", key=f"qa_ack_{key}", width="stretch"):
                st.session_state.acked.add(key)
                st.rerun()
            if box.button("◎  Ask about this", key=f"qa_ask_{key}", width="stretch"):
                st.session_state.prefill_q = (f"What happened at the {zl(sel['zone'])} around "
                                              f"{sel['first_ts'][11:16]}?")
                st.switch_page(PAGES["ask"])
            if box.button("▶  Open in replay", key=f"qa_rp_{key}", width="stretch"):
                st.switch_page(PAGES["replay"])
            box.download_button("⇩  Export evidence", json.dumps(sel, indent=2, default=str),
                                file_name=f"{day}_{sel['alert_id']}.json", mime="application/json",
                                key=f"qa_dl_{key}", width="stretch")
        else:
            box.markdown('<div style="color:#8A949E;font-size:0.8rem">Pick an alert to act on it.</div>',
                         unsafe_allow_html=True)
            if box.button("▶  Open replay", key="qa_rp_none", width="stretch"):
                st.switch_page(PAGES["replay"])


    # ---- bottom row ----
    b2, b3 = st.columns([1.55, 1], gap="small")
    with b2:
        saved = load_json("data/summaries.json") or {}
        by_gemini = day in saved
        summary = saved.get(day) or (
            f"{s['alerts']} alerts across {s['frames']:,} frames. Most serious: "
            f"\"{sorted(alerts, key=lambda a: ['Medium', 'High', 'Critical'].index(a['level']))[-1]['title']}\"."
            if alerts else "A routine day: every sighting matched normal activity or a known entity.")
        box = panel("ai", 'AI analysis <span class="stat ok">✔ COMPLETE</span>',
                    "summary by Gemini · times and counts checked" if by_gemini else "")
        tcol = ui.LEVEL_COLOUR[worst] if worst else "#3DDC84"
        tpct = {"Critical": 100, "High": 75, "Medium": 50}.get(worst, 8)
        ccol, cpct = ("#3DDC84", {"high": 92, "moderate": 60, "low": 30}.get(sel["confidence"], 0)) if sel else ("#5C6670", 0)
        activity = "Suspicious" if any(a["level"] in ("High", "Critical") for a in alerts) else "Unusual" if alerts else "Routine"
        a1, a2 = box.columns([1.05, 1])
        a1.markdown(f"""
<div class="arow"><span style="color:{tcol}">⚠</span><span class="k">Activity</span><b>{activity}</b></div>
<div class="arow"><span style="color:{tcol}">◆</span><span class="k">Threat</span><b style="color:{tcol}">{worst or 'None'}
  <span class="meter"><i style="width:{tpct}%;background:{tcol}"></i></span></b></div>
<div class="arow"><span style="color:#8A949E">?</span><span class="k">Intent</span><b style="color:#8A949E;font-weight:500">Not inferred</b></div>
<div class="arow"><span style="color:{ccol}">●</span><span class="k">Confidence</span><b>{sel['confidence'].title() if sel else '—'}
  <span class="meter"><i style="width:{cpct}%;background:{ccol}"></i></span></b></div>""", unsafe_allow_html=True)
        a2.markdown(f'<div style="font-size:0.86rem;line-height:1.5">{ui.esc(summary)}</div>'
                    f'<div style="color:#5C6670;font-size:0.7rem;margin-top:8px">Intent is never guessed: the agent '
                    f'reports what was seen and how sure it is.</div>', unsafe_allow_html=True)
        box.page_link(PAGES["alerts"], label="View alert details →")

    with b3:
        box = panel("overlay", "Zone overlay", "where activity happened")
        o1, o2 = box.columns([0.8, 1.6])
        show_alerts = o1.checkbox("Alerts", value=True, key="ov_alerts")
        show_heat = o1.checkbox("Heat map", value=True, key="ov_heat")
        show_restr = o1.checkbox("Restricted", value=True, key="ov_restr")
        show_lab = o1.checkbox("Labels", value=False, key="ov_lab")
        heat = {}
        if show_heat and not det.empty:
            heat = det.groupby("zone").size().to_dict()
        o2.markdown(site_map(heat=heat, alert_zones={a["zone"]: a["level"] for a in alerts if a["zone"]} if show_alerts else None,
                             restricted=show_restr, labels=show_lab, w=300, h=200), unsafe_allow_html=True)

    logs = idx.logs(day, kinds=["visit_start", "zone_change", "known", "vehicle", "uncertain", "visit_end"])
    tag = {"visit_start": ("SEEN", "#12202E", "#8FC3F5"), "zone_change": ("MOVE", "#1A1D2B", "#AEB8FF"),
           "known": ("KNOWN", "#0F241A", "#3DDC84"), "vehicle": ("VEHICLE", "#25210F", "#F2C94C"),
           "uncertain": ("UNSURE", "#2A1A0E", "#FF8A3D"), "visit_end": ("LEFT", "#161B21", "#8A949E")}
    rows_html = "".join(
        f'<div class="row"><span class="tt">{l["ts"][11:16]}</span>'
        f'<span class="tag" style="background:{tag[l["kind"]][1]};color:{tag[l["kind"]][2]}">{tag[l["kind"]][0]}</span>'
        f'<span>{ui.esc(l["text"])} <span style="color:#5C6670">[{l["record_id"]}]</span></span></div>'
        for l in logs[:120])
    box = panel("log", "Agent log", f"{len(logs)} entries · the agent's running memory of the day")
    box.markdown(f'<div class="log" style="max-height:260px;overflow-y:auto">{rows_html}</div>', unsafe_allow_html=True)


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
    st.iframe(tpl.replace("__DATA__", json.dumps(data)), height=880)   # our own template and data only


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
    q = q or st.session_state.pop("prefill_q", None)      # sent from the Command centre's quick actions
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


TRY_EXAMPLES = {
    "Intruder at night": ("backyard", "02:10", 0.5, "man in black hoodie crouching by the wall, looking around"),
    "Loitering 5 min": ("main_gate", "00:20", 5.0, "person in grey hoodie standing near the gate, looking around"),
    "Gate left open": ("main_gate", "23:40", 0.5, "gate left wide open, no one around"),
    "Smoke": ("garage", "14:00", 0.5, "grey smoke coming out of the garage roof"),
    "Guard, on schedule": ("perimeter_fence", "23:10", 1.0, "guard in high-vis vest walking along the fence"),
    "Guard, wrong hour": ("perimeter_fence", "01:30", 1.0, "guard in high-vis vest walking along the fence"),
    "Manager's car": ("parking", "08:40", 0.5, "white Toyota Innova parked"),
    "Hinglish": ("backyard", "01:00", 0.5, "do bande diwar ke paas khade hai"),
}


def _try_fill() -> None:
    pick = st.session_state.get("tf_example")
    if pick in TRY_EXAMPLES:
        z, t, m, txt = TRY_EXAMPLES[pick]
        st.session_state.tf_zone, st.session_state.tf_min, st.session_state.tf_text = z, m, txt
        st.session_state.tf_time = dt.time(int(t[:2]), int(t[3:]))
        st.session_state.pop("tf_result", None)      # a new example clears the last result


@st.cache_resource(show_spinner=False)
def _try_baseline():
    from agent.pipeline import default_baseline
    return default_baseline()


def page_try() -> None:
    from agent.llm_answer import _key
    from agent.tryframe import TRY_DAY, run_frame
    st.markdown('<div class="brand"><div class="logo"><div class="mark">◉</div><div><div class="name">ARGUS PANOPTES'
                '</div><div class="sub">Try a frame · type what the drone sees; the real agent judges it</div></div></div>'
                '<div class="chips"><span class="chip">same parser, memory and rules as the stored days</span></div></div>',
                unsafe_allow_html=True)
    st.session_state.setdefault("tf_zone", "backyard")
    st.session_state.setdefault("tf_time", dt.time(2, 10))
    st.session_state.setdefault("tf_min", 0.5)
    st.session_state.setdefault("tf_text", TRY_EXAMPLES["Intruder at night"][3])
    has_key = bool(_key())
    left, right = st.columns([1, 1.45], gap="small")
    with left:
        box = panel("tryin", "Frame", "pick an example or write your own")
        box.pills("Examples", list(TRY_EXAMPLES), key="tf_example", on_change=_try_fill, label_visibility="collapsed")
        c1, c2 = box.columns(2)
        c1.selectbox("Zone", list(ZONES), key="tf_zone", format_func=zl)
        c2.time_input("Time (IST)", key="tf_time", step=300)
        box.slider("Seen for", 0.5, 10.0, step=0.5, key="tf_min", format="%.1f min",
                   help="The frame repeats every 30 s, the drone's tracking rate, so rules that need time can fire.")
        box.text_area("What the drone sees", key="tf_text", height=110, max_chars=300)
        use_llm = box.toggle("Use Gemini for words the rules can't read", value=has_key, disabled=not has_key,
                             help=None if has_key else "No Gemini key on this server: unclear words are flagged 'uncertain'.")
        if box.button("▶  Run the agent", type="primary", width="stretch"):
            text = (st.session_state.tf_text or "").strip()
            if not text:
                st.warning("Type what the drone sees first.")
            else:
                with st.spinner("Reading the frame…"):
                    st.session_state.tf_result = run_frame(
                        st.session_state.tf_zone, st.session_state.tf_time.strftime("%H:%M"), text,
                        st.session_state.tf_min, _try_baseline(), use_llm=use_llm)
        box.caption(f"Runs as {day_label(TRY_DAY)}, so weekday schedules for known people and vehicles apply. "
                    "Nothing you type is stored.")
    with right:
        r = st.session_state.get("tf_result")
        if not r:
            box = panel("tryout", "Result")
            box.markdown('<div style="color:#8A949E;font-size:0.86rem">Pick an example or type a frame, then press '
                         '<b>Run the agent</b>.</div>', unsafe_allow_html=True)
            return
        rec = r["records"][0]
        box = panel("tryread", "1 · What the agent read",
                    f"{rec['zone'].replace('_', ' ')} · {rec['ts'][11:16]} · {len(r['records'])} frame(s)")
        if r["detections"]:
            box.dataframe(pd.DataFrame([{"Type": d.kind, "Label": d.label, "Colour": d.colour or "",
                                         "Action": d.action or d.condition or "",
                                         "Read by": "Gemini" if d.parser == "llm" else "rules"}
                                        for d in r["detections"]]), hide_index=True, width="stretch")
        else:
            box.markdown('<div style="color:#8A949E;font-size:0.84rem">No object found.</div>', unsafe_allow_html=True)
        if r["llm_used"]:
            note = "✨ The rules couldn't read every word, so those words went to Gemini (one call)."
        elif r["escalated"] and r["uncertain"]:
            why = f" ({r['llm_error'][:120]})" if r.get("llm_error") else ""
            note = ("⚠ Words the rules couldn't read were flagged **uncertain** for a human"
                    + (" (Gemini off)." if not use_llm else f"; Gemini didn't help{why}."))
        else:
            note = "✔ The rules understood every word: no Gemini call, no cost."
        box.markdown(note)
        if r["unexplained"]:
            box.caption("Words the rules didn't explain: " + "; ".join(f"“{u}”" for u in r["unexplained"]))
        box = panel("tryjudge", "2 · Judgement", "alerts with evidence, or why there is none")
        for a in r["alerts"]:
            box.markdown(ui.alert_html(a), unsafe_allow_html=True)
        if not r["alerts"]:
            lines = [i["text"] for i in r["info"]] + [c["title"] for c in r["context"]]
            box.markdown('<div class="ok" style="font-size:0.86rem">✔ No alert.</div>', unsafe_allow_html=True)
            for t in lines:
                box.markdown(f'<div class="ev">{ui.esc(t)}</div>', unsafe_allow_html=True)
            if not lines:
                box.caption("Nothing here breaks a rule at this place and time.")
        box.caption("From a single typed frame, rules that need a day of context can't fire: a repeat visit (R3), "
                    "an unattended package (R5), battery or telemetry (R6), a coverage gap (R9). The rule parser "
                    "also reads one object per clause, so “a guy dropped a parcel” finds the guy only: a known limit.")



def page_how() -> None:
    brand_bar("How it works", "architecture, rules and results")
    st.image(str(ROOT / "assets" / "architecture.svg"), width="stretch")
    st.markdown("""
<div class="panel"><h3>Why the name</h3><div style="font-size:0.88rem;line-height:1.6">In Greek myth, Argus Panoptes
was the hundred-eyed giant who kept watch for Hera. Hermes defeated him by lulling every eye to sleep at once. This
Argus has a rule for exactly that moment: R9 raises an alert when every zone has gone unwatched too long, for example
while the drone charges at night.</div></div>
<div class="panel"><h3>The agent loop, one record at a time</h3>
<ol style="margin:0;padding-left:20px;line-height:1.7">
<li><b>Perception.</b> A rule parser reads every frame (negations, synonyms, make and model). Only clauses it can't
explain go to Gemini, so the LLM is used on a small share of frames and never on routine ones.</li>
<li><b>Memory.</b> The tracker matches detections to entities, counts visits and measures dwell. A visit ends only
when the drone sees the entity is gone.</li>
<li><b>Judgement.</b> Rules R1–R10 raise evidence-graded alerts. Known entities are downgraded only inside their
schedule; "unusual" on its own is context, not an alarm.</li>
<li><b>Index.</b> Everything is written to a SQLite frame index that this dashboard and the question box read.</li>
<li><b>Questions.</b> A keyword router answers what it can, exactly and for free. Anything else goes to Gemini with
the day's alerts, objects, logs and charging periods. Its answer is shown only if every cited ID exists, every time
appears in the index, and each sentence matches the lines it cites. One failed check earns one corrected retry;
otherwise the agent falls back and says why.</li>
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
             ("R9", f"Zones unwatched ≥ {cfg['R9_coverage_gap']['min_unobserved_min']} min at night", "Medium"),
             ("R10", "Unknown vehicle, first visit, at night", "Medium")]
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
    st.Page(page_try, title="Try a frame", icon=":material/science:", url_path="try"),
    st.Page(page_how, title="How it works", icon=":material/schema:", url_path="how"),
]
PAGES = {p.url_path or "overview": p for p in pages}
st.navigation(pages, position="top").run()
