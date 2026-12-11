"""Shared look and feel for the dashboard: theme CSS and small HTML building blocks."""

from __future__ import annotations

import html

LEVEL_COLOUR = {"Critical": "#FF4B4B", "High": "#FF8A3D", "Medium": "#F2C94C", "Info": "#8A949E"}
LEVEL_ICON = {"Critical": "⛔", "High": "▲", "Medium": "●", "Info": "ℹ"}
KIND_ICON = {"person": "🧍", "car": "🚗", "truck": "🛻", "van": "🚐", "bike": "🏍️", "animal": "🐕",
             "package": "📦", "bag": "👜", "condition": "🔥"}
RULE_NAMES = {"R1": "Person at night", "R2": "Loitering", "R3": "Repeat unknown vehicle",
              "R4": "Restricted zone after hours", "R5": "Unattended object", "R6": "Drone safety",
              "R7": "Hazard", "R8": "Unusual vs normal days", "R9": "Coverage gap", "R10": "Unknown vehicle at night"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');
:root { --bg:#0A0D10; --panel:#101418; --panel2:#13181D; --line:#1F262D; --line2:#2A323B; --text:#E6EAEE;
        --muted:#8A949E; --dim:#5C6670; --blue:#5AA9FF; --green:#3DDC84; --amber:#F2C94C; --red:#FF4B4B;
        --cyan:#5AA9FF; --violet:#9AA6B2; }
html, body, [class*="css"], .stApp { font-family: 'Inter', sans-serif; }
.stApp { background: var(--bg); }
.block-container { padding-top: 3.6rem; padding-bottom: 2rem; max-width: 1640px; }
header[data-testid="stHeader"] { background: #07090B; border-bottom: 1px solid var(--line); }
header[data-testid="stHeader"] a, header[data-testid="stHeader"] [data-testid*="Nav"] span {
    text-transform: uppercase; letter-spacing: 0.06em; font-size: 0.8rem; font-weight: 600; }
h1, h2, h3, h4 { letter-spacing: 0; }
code, .mono { font-family: 'JetBrains Mono', monospace !important; }
p, li { font-size: 0.9rem; }

/* top status strip */
.brand { display:flex; align-items:center; justify-content:space-between; gap:16px; background: var(--panel);
         border:1px solid var(--line); border-radius:4px; padding:10px 16px; margin-bottom:12px; }
.brand .logo { display:flex; align-items:center; gap:12px; }
.brand .mark { width:30px; height:30px; display:grid; place-items:center; font-size:15px; color:var(--text);
               border:1px solid var(--line2); border-radius:3px; background:#0C1014; }
.brand .name { font-weight:800; font-size:1.05rem; letter-spacing:0.18em; }
.brand .sub { color:var(--muted); font-size:0.72rem; margin-top:1px; text-transform:uppercase; letter-spacing:0.08em; }
.chips { display:flex; gap:6px; flex-wrap:wrap; align-items:center; }
.chip { border:1px solid var(--line); background:#0C1014; color: var(--text); border-radius:3px;
        padding:4px 10px; font-size:0.7rem; font-weight:600; white-space:nowrap; text-transform:uppercase;
        letter-spacing:0.06em; font-family:'JetBrains Mono', monospace; }
.chip .dot { display:inline-block; width:7px; height:7px; border-radius:50%; margin-right:6px; vertical-align:middle; }
.live { animation: pulse 1.6s infinite; }
@keyframes pulse { 0% { box-shadow: 0 0 0 0 rgba(61,220,132,0.6);} 70% { box-shadow: 0 0 0 6px rgba(61,220,132,0);} 100% { box-shadow:0 0 0 0 rgba(61,220,132,0);} }

/* panels and tiles */
.panel { background: var(--panel); border:1px solid var(--line); border-radius:4px; padding:14px 16px; margin-bottom:12px; }
.panel h3, div[class*="st-key-p_"] h3 { font-size:0.74rem !important; font-weight:700; margin:0 0 10px 0; color:var(--text);
            display:flex; justify-content:space-between; align-items:center; text-transform:uppercase; letter-spacing:0.09em; }
.panel h3 .hint, div[class*="st-key-p_"] h3 .hint { color:var(--dim); font-weight:500; font-size:0.68rem;
            text-transform:none; letter-spacing:0; }
.tile { background: var(--panel); border:1px solid var(--line); border-radius:4px; padding:14px 16px; height:100%;
        position:relative; overflow:hidden; }
.tile .lbl { color:var(--muted); font-size:0.68rem; font-weight:700; text-transform:uppercase; letter-spacing:0.09em; }
.tile .val { font-size:1.8rem; font-weight:700; margin-top:4px; line-height:1.1; font-family:'JetBrains Mono', monospace; }
.tile .foot { color:var(--muted); font-size:0.75rem; margin-top:6px; }
.tile .ico { position:absolute; right:12px; top:10px; font-size:1.1rem; opacity:0.6; }
.tile.glow { box-shadow: inset 3px 0 0 0 var(--glow); }

/* key-value status table */
.kvt { width:100%; border-collapse:collapse; font-size:0.82rem; }
.kvt td { padding:5px 0; vertical-align:top; }
.kvt td:first-child { color:var(--muted); width:44%; }
.kvt td:last-child { font-family:'JetBrains Mono', monospace; font-size:0.78rem; color:var(--text); }
.ok { color:var(--green) !important; } .warn { color:var(--amber) !important; } .bad { color:var(--red) !important; }
.stat { display:inline-flex; align-items:center; gap:6px; font-size:0.68rem; font-weight:700; letter-spacing:0.08em; }

/* HUD frame viewer */
.hud { position:relative; height:470px; border:1px solid var(--line2); border-radius:3px; overflow:hidden;
       background:
         radial-gradient(ellipse at 50% 50%, rgba(255,255,255,0.035), rgba(0,0,0,0) 65%),
         repeating-linear-gradient(0deg, rgba(255,255,255,0.025) 0 1px, transparent 1px 40px),
         repeating-linear-gradient(90deg, rgba(255,255,255,0.025) 0 1px, transparent 1px 40px), #0B0E11;
       font-family:'JetBrains Mono', monospace; color:#DDE3E8; }
.hud .tl, .hud .tr, .hud .bl, .hud .br { position:absolute; font-size:0.78rem; line-height:1.45; }
.hud .tl { left:16px; top:14px; } .hud .tr { right:16px; top:14px; text-align:right; }
.hud .bl { left:16px; bottom:12px; } .hud .br { right:16px; bottom:12px; text-align:right; }
.hud .lab { color:#7D8791; }
.hud .frame { position:absolute; left:14%; right:14%; top:22%; bottom:22%; }
.hud .frame i { position:absolute; width:26px; height:26px; border-color:#C9D1D8; border-style:solid; opacity:0.8; }
.hud .frame i:nth-child(1) { left:0; top:0; border-width:1.5px 0 0 1.5px; }
.hud .frame i:nth-child(2) { right:0; top:0; border-width:1.5px 1.5px 0 0; }
.hud .frame i:nth-child(3) { left:0; bottom:0; border-width:0 0 1.5px 1.5px; }
.hud .frame i:nth-child(4) { right:0; bottom:0; border-width:0 1.5px 1.5px 0; }
.hud .xh { position:absolute; left:50%; top:50%; width:44px; height:44px; transform:translate(-50%,-50%); opacity:0.35; }
.hud .xh:before, .hud .xh:after { content:""; position:absolute; background:#C9D1D8; }
.hud .xh:before { left:50%; top:0; bottom:0; width:1px; } .hud .xh:after { top:50%; left:0; right:0; height:1px; }
.hud .desc { position:absolute; left:18%; right:18%; top:50%; transform:translateY(-50%); text-align:center;
             font-size:1.12rem; line-height:1.55; z-index:2; }
.hud .tgt { display:inline-block; border:1.5px solid var(--c, #C9D1D8); padding:10px 14px; background:rgba(10,13,16,0.75); }
.hud .tgt .cap { display:block; font-size:0.66rem; color:var(--c, #C9D1D8); letter-spacing:0.1em; margin-bottom:4px;
                 text-transform:uppercase; text-align:left; }
.hud .dets { margin-top:10px; display:flex; gap:6px; justify-content:center; flex-wrap:wrap; }
.hud .dets span { font-size:0.68rem; padding:2px 8px; border:1px solid var(--line2); color:#AFC0CF; background:#0D1115; }
.hud .tabs { position:absolute; left:16px; top:62px; display:flex; border:1px solid var(--line2); }
.hud .tabs span { font-size:0.66rem; padding:3px 10px; color:#7D8791; border-right:1px solid var(--line2); }
.hud .tabs span:last-child { border-right:none; } .hud .tabs span.on { color:var(--text); background:#1A2027; box-shadow: inset 0 -2px 0 var(--blue); }
.hud .scale { position:absolute; top:22%; bottom:22%; width:8px; border-left:1px solid #39424B; }
.hud .scale.l { left:6%; } .hud .scale.r { right:6%; border-left:none; border-right:1px solid #39424B; }
.hud .night { position:absolute; inset:0; background: rgba(8,14,40,0.28); pointer-events:none; }

/* tracks list */
.trk { display:grid; grid-template-columns: 24px 1fr auto; gap:10px; align-items:center; padding:7px 0;
       border-bottom:1px solid var(--line); font-size:0.82rem; }
.trk:last-child { border-bottom:none; }
.trk .sym { font-size:1rem; text-align:center; }
.trk .n { font-weight:600; font-family:'JetBrains Mono', monospace; font-size:0.78rem; }
.trk .s { color:var(--muted); font-size:0.72rem; }
.bars { display:inline-flex; gap:2px; align-items:flex-end; height:14px; }
.bars i { width:4px; background:#2A323B; display:inline-block; }
.bars i.on { background: var(--green); }

/* analysis rows */
.arow { display:grid; grid-template-columns: 22px 92px 1fr; gap:8px; align-items:center; padding:7px 0; font-size:0.84rem; }
.arow .k { color:var(--muted); } .arow b { font-weight:600; }
.meter { height:5px; background:#222A33; width:110px; display:inline-block; vertical-align:middle; margin-left:10px; }
.meter i { display:block; height:100%; }

/* alerts */
.alert { display:grid; grid-template-columns: 3px 1fr; background: var(--panel); border:1px solid var(--line);
         border-radius:3px; overflow:hidden; margin-bottom:8px; }
.alert:hover { border-color: var(--line2); }
.alert .stripe { background: var(--c); }
.alert .body { padding:11px 14px; }
.alert .top { display:flex; justify-content:space-between; gap:10px; align-items:center; }
.alert .title { font-weight:600; font-size:0.92rem; }
.alert .meta { color:var(--muted); font-size:0.74rem; margin-top:4px; display:flex; gap:10px; flex-wrap:wrap; align-items:center;
               font-family:'JetBrains Mono', monospace; }
.sev { font-size:0.64rem; font-weight:700; padding:2px 7px; border-radius:2px; color:#0A0D10; letter-spacing:0.08em;
       font-family:'JetBrains Mono', monospace; }
.rule { font-size:0.66rem; font-weight:600; padding:2px 7px; border-radius:2px; background:#161B21; color:#AEB8C2;
        border:1px solid var(--line2); }
.conf { display:inline-flex; gap:2px; vertical-align:middle; }
.conf i { width:12px; height:5px; background:#2A323B; display:inline-block; }
.conf i.on { background: var(--green); }
.grid2 { display:grid; grid-template-columns: 1.25fr 1fr; gap:22px; margin-top:12px; }
.sec { color:var(--muted); font-size:0.66rem; font-weight:700; text-transform:uppercase; letter-spacing:0.1em; margin:4px 0 6px; }
.ev { font-family:'JetBrains Mono', monospace; font-size:0.76rem; color:#C3CBD3; padding:6px 0; border-bottom:1px dashed #1E252C; }
.ev .t { color: var(--blue); margin-right:8px; }
.ev .ids { color: var(--dim); }
.note { background: rgba(242,201,76,0.06); border:1px solid rgba(242,201,76,0.3); color:#F1DFA6;
        border-radius:3px; padding:7px 11px; font-size:0.78rem; margin:8px 0; }
ul.clean { margin:0; padding-left:18px; } ul.clean li { margin:3px 0; font-size:0.84rem; }

/* log table */
.log { font-family:'JetBrains Mono', monospace; font-size:0.74rem; }
.log .row { display:grid; grid-template-columns: 54px 78px 1fr; gap:10px; padding:5px 4px; border-bottom:1px solid #171C22; }
.log .row:hover { background:#13181D; }
.log .tt { color:#8FB8E0; }
.tag { font-size:0.62rem; font-weight:700; padding:1px 6px; border-radius:2px; text-align:center; letter-spacing:0.06em; }

/* entity cards */
.ents { display:grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap:10px; }
.ent { background: var(--panel); border:1px solid var(--line); border-radius:3px; padding:12px; }
.ent .e1 { display:flex; gap:10px; align-items:center; }
.ent .em { font-size:1.3rem; width:38px; height:38px; display:grid; place-items:center; border-radius:3px; background:#161B21;
           border:1px solid var(--line2); }
.ent .nm { font-weight:600; font-size:0.88rem; }
.ent .id { color:var(--muted); font-size:0.72rem; font-family:'JetBrains Mono', monospace; }
.ent .st { display:flex; gap:14px; margin-top:10px; color:var(--muted); font-size:0.74rem; }
.ent .st b { color:var(--text); font-size:0.95rem; display:block; font-family:'JetBrains Mono', monospace; }
.badge { font-size:0.64rem; font-weight:700; padding:2px 7px; border-radius:2px; margin-top:8px; display:inline-block;
         letter-spacing:0.06em; text-transform:uppercase; }

/* chat */
.cite { display:inline-block; font-family:'JetBrains Mono', monospace; font-size:0.7rem; padding:1px 6px;
        border-radius:2px; background:#121A24; color:#8FC3F5; border:1px solid #22344A; margin:2px 3px 0 0; }
div[data-testid="stChatMessage"] { background: var(--panel); border:1px solid var(--line); border-radius:4px; }

/* bordered Streamlit containers used as panels: st.container(border=True, key="p_...") */
div[class*="st-key-p_"] { background: var(--panel) !important; border:1px solid var(--line) !important;
                          border-radius:4px !important; padding:12px 14px !important; }

/* alert picker on the command centre: a radio list styled as cards */
div[class*="st-key-pick_"] [role="radiogroup"] { gap:6px; display:flex; flex-direction:column; }
div[class*="st-key-pick_"] [role="radiogroup"] > div { background:#0D1115; border:1px solid var(--line);
    border-left:3px solid var(--c, #5C6670); border-radius:2px; padding:7px 10px; width:100%; }
div[class*="st-key-pick_"] [role="radiogroup"] > div:has(input:checked) { background:#18202A; border-color:#34404C;
    border-left-color: var(--c, #5C6670); }
div[class*="st-key-pick_"] [role="radiogroup"] > div:hover { border-color:#34404C; border-left-color: var(--c, #5C6670); }
div[class*="st-key-pick_"] label[data-testid="stRadioOption"] > div > div:first-child { display:none; }
div[class*="st-key-pick_"] label[data-testid="stRadioOption"] p { font-size:0.84rem; font-weight:600; }
div[class*="st-key-pick_"] [role="radiogroup"] > div > div { margin-left:0 !important; padding-left:0 !important; }
div[class*="st-key-pick_"] [role="radiogroup"] > div > div p, div[class*="st-key-pick_"] [role="radiogroup"] > div > div {
    font-family:'JetBrains Mono', monospace; font-size:0.68rem; color:var(--muted); }

.kvt, .kvt tr, .kvt td, .kvt tbody { border:none !important; background:transparent !important; }

/* streamlit widgets */
.stButton > button, .stDownloadButton > button, a[data-testid="stPageLink-NavLink"] {
    border-radius:3px; border:1px solid var(--line2); background:#13181D; font-weight:600; justify-content:flex-start; }
.stButton > button:hover, .stDownloadButton > button:hover { border-color: var(--blue); color: var(--text); background:#18202A; }
div[data-testid="stDataFrame"] { border:1px solid var(--line); border-radius:3px; overflow:hidden; }
div[data-baseweb="select"] > div { border-radius:3px !important; background:#0C1014 !important; }
div[data-testid="stChatInput"] textarea { font-size:0.9rem; }
.stTabs [data-baseweb="tab-list"] { gap: 4px; }

/* phone menu drawer (Streamlit turns the top nav into a sidebar on small screens) */
section[data-testid="stSidebar"] { background:#07090B !important; border-right:1px solid var(--line); }
[data-testid="stSidebarNav"]::before { content:"◉  ARGUS PANOPTES"; display:block; font-weight:800; letter-spacing:0.16em;
    font-size:0.82rem; color:var(--text); padding:2px 14px 14px; margin-bottom:10px; border-bottom:1px solid var(--line); }
[data-testid="stSidebarNavItems"] { gap:2px; }
a[data-testid="stSidebarNavLink"] { min-height:46px; border-radius:2px; padding:0 12px; border-left:3px solid transparent; }
a[data-testid="stSidebarNavLink"] p { text-transform:uppercase; letter-spacing:0.08em; font-size:0.8rem !important;
    font-weight:600; color:#AEB8C2; }
a[data-testid="stSidebarNavLink"][aria-current="page"] { background:#18202A; border-left-color:var(--blue); }
a[data-testid="stSidebarNavLink"][aria-current="page"] p { color:var(--text); }
a[data-testid="stSidebarNavLink"]:hover { background:#13181D; }

/* phones and narrow windows */
@media (max-width: 760px) {
  .block-container { padding-left:0.75rem; padding-right:0.75rem; padding-top:3.4rem; }
  .brand { flex-direction:column; align-items:flex-start; gap:10px; padding:10px 12px; }
  .brand .name { font-size:0.95rem; letter-spacing:0.12em; white-space:nowrap; }
  .brand .sub { font-size:0.64rem; }
  .chips { gap:4px; }
  .chip { font-size:0.6rem; padding:3px 7px; white-space:normal; }
  .hud { height:400px; }
  .hud .desc { left:9%; right:9%; font-size:0.95rem; }
  .hud .frame { left:7%; right:7%; }
  .hud .tl, .hud .tr, .hud .bl, .hud .br { font-size:0.66rem; }
  .hud .tabs { top:54px; } .hud .tabs span { font-size:0.58rem; padding:2px 6px; }
  .hud .scale { display:none; }
  .log .row { grid-template-columns: 42px 62px 1fr; gap:6px; font-size:0.7rem; }
  .grid2 { grid-template-columns: 1fr; gap:10px; }
  .arow { grid-template-columns: 20px 84px 1fr; font-size:0.8rem; }
  .meter { width:70px; }
  .alert .top { flex-wrap:wrap; }
  .ents { grid-template-columns: 1fr; }
}
/* on phones the command centre leads with the alerts, then the frame viewer, then drone status */
@media (max-width: 640px) {
  .st-key-cc_top [data-testid="stHorizontalBlock"] > div:nth-child(3) { order:-2; }
  .st-key-cc_top [data-testid="stHorizontalBlock"] > div:nth-child(2) { order:-1; }
}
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
            f'<circle cx="60" cy="60" r="{r}" stroke="#222A33" stroke-width="8" fill="none"/>'
            f'<circle cx="60" cy="60" r="{r}" stroke="{colour}" stroke-width="8" fill="none" stroke-linecap="butt" '
            f'stroke-dasharray="{c:.1f}" stroke-dashoffset="{off:.1f}" transform="rotate(-90 60 60)" '
            f'/>'
            f'<text x="60" y="64" text-anchor="middle" fill="#E7EBF3" font-size="20" font-weight="600" '
            f'font-family="JetBrains Mono">{txt}</text></svg>'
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
