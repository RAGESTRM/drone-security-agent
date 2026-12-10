"""Shared look and feel for the dashboard: theme CSS and small HTML building blocks."""

from __future__ import annotations

import html

LEVEL_COLOUR = {"Critical": "#FF4D5E", "High": "#FF8A3D", "Medium": "#FFC53D", "Info": "#8B93A7"}
LEVEL_ICON = {"Critical": "⛔", "High": "▲", "Medium": "●", "Info": "ℹ"}
KIND_ICON = {"person": "🧍", "car": "🚗", "truck": "🛻", "van": "🚐", "bike": "🏍️", "animal": "🐕",
             "package": "📦", "bag": "👜", "condition": "🔥"}
RULE_NAMES = {"R1": "Person at night", "R2": "Loitering", "R3": "Repeat unknown vehicle",
              "R4": "Restricted zone after hours", "R5": "Unattended object", "R6": "Drone safety",
              "R7": "Hazard", "R8": "Unusual vs normal days", "R9": "Coverage gap"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap');
:root { --bg:#070B14; --panel:#0E1524; --panel2:#121B2E; --line:#1E2A40; --text:#E7EBF3; --muted:#8B95AB;
        --cyan:#22D3EE; --violet:#A78BFA; --amber:#F5A524; --green:#34D399; --red:#FF4D5E; }
html, body, [class*="css"], .stApp { font-family: 'Inter', sans-serif; }
.stApp { background: radial-gradient(1200px 600px at 10% -10%, #10213F 0%, rgba(7,11,20,0) 60%),
                     radial-gradient(900px 500px at 110% 0%, #1C1240 0%, rgba(7,11,20,0) 55%), var(--bg); }
.block-container { padding-top: 4.2rem; padding-bottom: 3rem; max-width: 1480px; }
header[data-testid="stHeader"] { background: rgba(7,11,20,0.85); backdrop-filter: blur(8px);
                                 border-bottom: 1px solid var(--line); }
h1, h2, h3, h4 { letter-spacing: -0.01em; }
code, .mono { font-family: 'JetBrains Mono', monospace !important; }

/* top brand bar */
.brand { display:flex; align-items:center; justify-content:space-between; gap:16px;
         background: linear-gradient(90deg, rgba(34,211,238,0.10), rgba(167,139,250,0.08) 60%, rgba(245,165,36,0.08));
         border:1px solid var(--line); border-radius:16px; padding:14px 20px; margin-bottom:18px; }
.brand .logo { display:flex; align-items:center; gap:12px; }
.brand .mark { width:40px; height:40px; border-radius:12px; display:grid; place-items:center; font-size:20px;
               background: linear-gradient(135deg, #22D3EE 0%, #A78BFA 100%); box-shadow: 0 0 24px rgba(34,211,238,0.35); }
.brand .name { font-weight:800; font-size:1.25rem; letter-spacing:0.08em; }
.brand .sub { color:var(--muted); font-size:0.82rem; margin-top:1px; }
.chips { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
.chip { border:1px solid var(--line); background: var(--panel); color: var(--text); border-radius:999px;
        padding:5px 12px; font-size:0.78rem; font-weight:600; white-space:nowrap; }
.chip .dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; vertical-align:middle; }
.live { animation: pulse 1.6s infinite; }
@keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(52,211,153,0.6);} 70% { box-shadow: 0 0 0 8px rgba(52,211,153,0);} 100% { box-shadow:0 0 0 0 rgba(52,211,153,0);} }

/* panels and tiles */
.panel { background: linear-gradient(180deg, var(--panel2), var(--panel)); border:1px solid var(--line);
         border-radius:16px; padding:16px 18px; margin-bottom:16px; }
.panel h3 { font-size:0.95rem; font-weight:700; margin:0 0 12px 0; color:var(--text); display:flex;
            justify-content:space-between; align-items:center; }
.panel h3 .hint { color:var(--muted); font-weight:500; font-size:0.78rem; }
.tile { background: linear-gradient(180deg, var(--panel2), var(--panel)); border:1px solid var(--line);
        border-radius:16px; padding:16px 18px; height:100%; position:relative; overflow:hidden; }
.tile .lbl { color:var(--muted); font-size:0.78rem; font-weight:600; text-transform:uppercase; letter-spacing:0.06em; }
.tile .val { font-size:2.1rem; font-weight:800; margin-top:4px; line-height:1.1; }
.tile .foot { color:var(--muted); font-size:0.8rem; margin-top:6px; }
.tile .ico { position:absolute; right:14px; top:12px; font-size:1.5rem; opacity:0.85; }
.tile.glow { box-shadow: inset 0 0 0 1px var(--glow), 0 0 28px -8px var(--glow); }

/* alerts */
.alert { display:grid; grid-template-columns: 6px 1fr; background: var(--panel); border:1px solid var(--line);
         border-radius:14px; overflow:hidden; margin-bottom:10px; transition: transform .15s; }
.alert:hover { transform: translateY(-1px); border-color:#2B3A57; }
.alert .stripe { background: var(--c); box-shadow: 0 0 18px var(--c); }
.alert .body { padding:12px 16px; }
.alert .top { display:flex; justify-content:space-between; gap:10px; align-items:center; }
.alert .title { font-weight:700; font-size:0.98rem; }
.alert .meta { color:var(--muted); font-size:0.78rem; margin-top:4px; display:flex; gap:10px; flex-wrap:wrap; align-items:center; }
.sev { font-size:0.7rem; font-weight:800; padding:3px 9px; border-radius:999px; color:#0A0F1A; letter-spacing:0.04em; }
.rule { font-size:0.7rem; font-weight:600; padding:2px 8px; border-radius:6px; background:#18233A; color:#B9C3D8;
        border:1px solid #24324D; }
.conf { display:inline-flex; gap:3px; vertical-align:middle; }
.conf i { width:14px; height:6px; border-radius:2px; background:#24324D; display:inline-block; }
.conf i.on { background: var(--cyan); box-shadow: 0 0 6px var(--cyan); }
.grid2 { display:grid; grid-template-columns: 1.25fr 1fr; gap:22px; margin-top:12px; }
.sec { color:var(--muted); font-size:0.72rem; font-weight:700; text-transform:uppercase; letter-spacing:0.08em; margin:4px 0 6px; }
.ev { font-family:'JetBrains Mono', monospace; font-size:0.8rem; color:#C8D0E0; padding:6px 0;
      border-bottom:1px dashed #1D2840; }
.ev .t { color: var(--cyan); margin-right:8px; }
.ev .ids { color: var(--muted); }
.note { background: rgba(255,197,61,0.08); border:1px solid rgba(255,197,61,0.35); color:#FFE3A3;
        border-radius:10px; padding:8px 12px; font-size:0.82rem; margin:8px 0; }
ul.clean { margin:0; padding-left:18px; } ul.clean li { margin:3px 0; font-size:0.88rem; }

/* log table */
.log { font-family:'JetBrains Mono', monospace; font-size:0.78rem; }
.log .row { display:grid; grid-template-columns: 62px 86px 1fr; gap:10px; padding:6px 4px; border-bottom:1px solid #18223A; }
.log .row:hover { background:#111A2C; }
.log .tt { color:#7FA7C9; }
.tag { font-size:0.68rem; font-weight:700; padding:1px 7px; border-radius:6px; text-align:center; }

/* entity cards */
.ents { display:grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap:12px; }
.ent { background: var(--panel); border:1px solid var(--line); border-radius:14px; padding:14px; }
.ent .e1 { display:flex; gap:10px; align-items:center; }
.ent .em { font-size:1.6rem; width:44px; height:44px; display:grid; place-items:center; border-radius:12px; background:#15203A; }
.ent .nm { font-weight:700; font-size:0.92rem; }
.ent .id { color:var(--muted); font-size:0.75rem; }
.ent .st { display:flex; gap:14px; margin-top:10px; color:var(--muted); font-size:0.78rem; }
.ent .st b { color:var(--text); font-size:1rem; display:block; }
.badge { font-size:0.68rem; font-weight:700; padding:2px 8px; border-radius:999px; margin-top:8px; display:inline-block; }

/* chat */
.cite { display:inline-block; font-family:'JetBrains Mono', monospace; font-size:0.72rem; padding:2px 7px;
        border-radius:6px; background:#122038; color:#8FD3F5; border:1px solid #1F3558; margin:2px 3px 0 0; }
div[data-testid="stChatMessage"] { background: var(--panel); border:1px solid var(--line); border-radius:14px; }

/* bordered Streamlit containers used as panels: st.container(border=True, key="p_...") */
div[class*="st-key-p_"] { background: linear-gradient(180deg, var(--panel2), var(--panel)) !important;
                          border:1px solid var(--line) !important; border-radius:16px !important; padding:16px 18px !important; }
div[class*="st-key-p_"] h3 { font-size:0.95rem; font-weight:700; margin:0 0 4px 0; display:flex; gap:8px; align-items:baseline; }
div[class*="st-key-p_"] h3 .hint { color:var(--muted); font-weight:500; font-size:0.78rem; }

/* streamlit widgets */
div[data-testid="stMetric"] { background: transparent; }
.stTabs [data-baseweb="tab-list"] { gap: 6px; }
.stButton > button { border-radius:10px; border:1px solid var(--line); background: var(--panel2); font-weight:600; }
.stButton > button:hover { border-color: var(--cyan); color: var(--cyan); }
div[data-testid="stDataFrame"] { border:1px solid var(--line); border-radius:12px; overflow:hidden; }
</style>
"""


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def sev(level: str) -> str:
    return f'<span class="sev" style="background:{LEVEL_COLOUR.get(level, "#888")}">{level.upper()}</span>'


def conf_meter(conf: str) -> str:
    n = {"low": 1, "moderate": 2, "high": 3}.get(conf, 0)
    bars = "".join(f'<i class="{"on" if k < n else ""}"></i>' for k in range(3))
    return f'<span class="conf" title="confidence: {conf}">{bars}</span> <span>{conf} confidence</span>'


def rule_chips(rules: list[str]) -> str:
    return " ".join(f'<span class="rule" title="{esc(RULE_NAMES.get(r, r))}">{r} · {esc(RULE_NAMES.get(r, r))}</span>'
                    for r in rules)


def tile(label: str, value, foot: str = "", icon: str = "", glow: str | None = None, colour: str | None = None) -> str:
    style = f' style="--glow:{glow}"' if glow else ""
    vstyle = f' style="color:{colour}"' if colour else ""
    return (f'<div class="tile{" glow" if glow else ""}"{style}><div class="ico">{icon}</div>'
            f'<div class="lbl">{esc(label)}</div><div class="val"{vstyle}>{value}</div>'
            f'<div class="foot">{foot}</div></div>')


def ring(pct: float | None, label: str, colour: str, sub: str = "") -> str:
    """Circular gauge as inline SVG."""
    p = 0 if pct is None else max(0.0, min(100.0, pct))
    r, c = 42, 2 * 3.14159 * 42
    off = c * (1 - p / 100)
    txt = "—" if pct is None else f"{p:.0f}%"
    return (f'<div style="text-align:center"><svg width="120" height="120" viewBox="0 0 120 120">'
            f'<circle cx="60" cy="60" r="{r}" stroke="#1E2A40" stroke-width="10" fill="none"/>'
            f'<circle cx="60" cy="60" r="{r}" stroke="{colour}" stroke-width="10" fill="none" stroke-linecap="round" '
            f'stroke-dasharray="{c:.1f}" stroke-dashoffset="{off:.1f}" transform="rotate(-90 60 60)" '
            f'style="filter:drop-shadow(0 0 6px {colour})"/>'
            f'<text x="60" y="64" text-anchor="middle" fill="#E7EBF3" font-size="22" font-weight="800" '
            f'font-family="Inter">{txt}</text></svg>'
            f'<div style="font-weight:700;font-size:0.85rem;margin-top:-4px">{esc(label)}</div>'
            f'<div style="color:#8B95AB;font-size:0.75rem">{esc(sub)}</div></div>')


def group_evidence(observed: list[dict]) -> list[dict]:
    groups: list[dict] = []
    for o in observed:
        body = o["text"][6:] if o["text"][:5].count(":") == 1 else o["text"]
        if groups and groups[-1]["body"] == body:
            groups[-1].update(end=o["ts"][11:16], last=o["record_id"], n=groups[-1]["n"] + 1)
        else:
            groups.append({"body": body, "start": o["ts"][11:16], "end": o["ts"][11:16],
                           "first": o["record_id"], "last": o["record_id"], "n": 1})
    return groups


def alert_html(a: dict, expanded: bool = True, acked: bool = False) -> str:
    c = LEVEL_COLOUR.get(a["level"], "#888")
    span = a["first_ts"][11:16] + ("–" + a["last_ts"][11:16] if a["last_ts"][11:16] != a["first_ts"][11:16] else "")
    meta = (f'<span>{a["alert_id"]}</span><span>🕒 {span}</span><span>{conf_meter(a["confidence"])}</span>'
            f'<span>{len(a["observed"])} frame{"s" if len(a["observed"]) != 1 else ""} of evidence</span>'
            + ('<span style="color:#34D399">✔ acknowledged</span>' if acked else ""))
    head = (f'<div class="alert" style="--c:{c}"><div class="stripe"></div><div class="body">'
            f'<div class="top"><div class="title">{LEVEL_ICON.get(a["level"], "")} {esc(a["title"])}</div>{sev(a["level"])}</div>'
            f'<div class="meta">{meta}</div>')
    if not expanded:
        return head + "</div></div>"
    groups = group_evidence(a["observed"])
    ev = "".join(
        f'<div class="ev"><span class="t">{g["start"]}{"–" + g["end"] if g["end"] != g["start"] else ""}</span>'
        f'{esc(g["body"])} <span class="ids">[{g["first"]}{"–" + g["last"] if g["n"] > 1 else ""}'
        f'{f" · {g[chr(110)]} frames" if g["n"] > 1 else ""}]</span></div>' for g in groups[:7])
    if len(groups) > 7:
        ev += f'<div class="ev ids">… {len(groups) - 7} more</div>'
    notes = "".join(f'<div class="note">⚠ {esc(n)}</div>' for n in a["notes"])
    inf = "".join(f"<li>{esc(x)}</li>" for x in a["inferred"])
    acts = "".join(f"<li>{esc(x)}</li>" for x in a["actions"])
    body = (f'<div style="margin-top:8px">{rule_chips(a["rules"])}</div>'
            f'<div class="grid2"><div><div class="sec">Observed</div>{ev}</div>'
            f'<div><div class="sec">Inferred</div><ul class="clean">{inf}</ul>{notes}'
            f'<div class="sec" style="margin-top:10px">Recommended action</div><ul class="clean">{acts}</ul></div></div>')
    return head + body + "</div></div>"
