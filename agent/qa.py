"""Question box: answers follow-up questions from the index.

Two layers, same rule for both (item E from the architecture attack):
  every answer cites the frame IDs it rests on, and if nothing in the index matches,
  the answer is "no record" -- never a guess.

  1. Keyword router (always available, free): reads the question for a time range, object
     kinds, zone and a specific entity, runs the matching index query, and formats the rows.
  2. LLM answer (optional, Block 10): for questions the router can't map, the matching rows
     are retrieved first and Gemini may only answer from them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .index import Index
from .perception import NOUNS
from .simulator import ZONES

VEHICLE_KINDS = ["car", "truck", "van", "bike"]
KIND_WORDS: dict[str, list[str]] = {k: [k] for k in NOUNS}
for kind, words in NOUNS.items():
    for w in words:
        KIND_WORDS.setdefault(w, [kind])
KIND_WORDS.update({"vehicle": VEHICLE_KINDS, "vehicles": VEHICLE_KINDS, "trucks": ["truck"], "cars": ["car"],
                   "vans": ["van"], "people": ["person"], "persons": ["person"], "packages": ["package"],
                   "parcels": ["package"], "animals": ["animal"], "dogs": ["animal"], "bags": ["bag"],
                   "hazard": ["condition"], "hazards": ["condition"], "smoke": ["condition"], "fire": ["condition"]})


@dataclass
class Answer:
    text: str
    frames: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    intent: str = ""
    filters: dict = field(default_factory=dict)
    note: str = ""          # how the answer was produced (e.g. why Gemini was or wasn't used)


def _hhmm(h: str, m: str | None, ampm: str | None) -> str:
    hour = int(h) % 24
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{int(m or 0):02d}"


def parse_time_range(q: str) -> list[tuple[str, str]] | None:
    """Returns one or two (start, end) ranges; two when the range wraps past midnight."""
    q = q.lower()
    if "midnight" in q:
        return [("23:30", "23:59:59"), ("00:00", "00:30")]
    if re.search(r"\b(at night|overnight|night time|nighttime|during the night)\b", q):
        return [("22:00", "23:59:59"), ("00:00", "05:00")]
    t = r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?"
    m = re.search(rf"(?:between|from)\s+{t}\s*(?:and|to|-)\s*{t}", q)
    if m:
        a, b = _hhmm(*m.group(1, 2, 3)), _hhmm(*m.group(4, 5, 6))
        return [(a, b)] if a <= b else [(a, "23:59:59"), ("00:00", b)]
    m = re.search(rf"\bafter\s+{t}", q)
    if m:
        return [(_hhmm(*m.groups()), "23:59:59")]
    m = re.search(rf"\bbefore\s+{t}", q)
    if m:
        return [("00:00", _hhmm(*m.groups()))]
    m = re.search(rf"\b(?:at|around)\s+{t}\b", q)
    if m and (m.group(2) or m.group(3)):
        hh, mm = map(int, _hhmm(*m.groups()).split(":"))
        lo, hi = max(0, hh * 60 + mm - 15), min(1439, hh * 60 + mm + 15)
        return [(f"{lo // 60:02d}:{lo % 60:02d}", f"{hi // 60:02d}:{hi % 60:02d}")]
    return None


def parse_kinds(q: str) -> list[str] | None:
    kinds: list[str] = []
    for tok in re.findall(r"[a-z]+", q.lower()):
        for k in KIND_WORDS.get(tok, []):
            if k not in kinds:
                kinds.append(k)
    return kinds or None


def parse_zone(q: str) -> str | None:
    low = q.lower()
    for z, info in ZONES.items():
        if info["label"] in low or z.replace("_", " ") in low:
            return z
    if re.search(r"\bgate\b", low):
        return "main_gate"
    if re.search(r"\bfence\b", low):
        return "perimeter_fence"
    return None


def match_entity(idx: Index, day: str, q: str) -> dict | None:
    """A specific entity named in the question: 'the blue F150', 'grey hoodie', 'the guard'."""
    low = q.lower()
    best, best_score = None, 0
    for e in idx.entities(day):
        words = {w for w in re.findall(r"[a-z0-9\-]+", (e["label"] or "").lower())
                 if w not in ("person", "in", "a", "the", "vest")}
        for extra in (e["make"], e["model"], e["descriptor"]):
            if extra:
                words |= set(re.findall(r"[a-z0-9\-]+", extra.lower()))
        if "guard" in low and e["descriptor"] == "high-vis":
            words.add("guard")
        score = sum(1 for w in words if re.search(rf"\b{re.escape(w)}\b", low))
        if score > best_score:
            best, best_score = e, score
    return best if best_score >= 1 and best and (best["make"] or best["descriptor"] or best_score >= 2) else None


def _visit_status(idx: Index, day: str, events: list[dict]) -> dict:
    """Say, per event, whether its visit matched a known entity or raised an alert.
    Without this, 'was the night guard here?' would list a lookalike that set off an alert."""
    known = {l["ts"]: l["text"] for l in idx.logs(day, kinds=["known"])}
    alerts = idx.alerts(day)
    out = {}
    for e in events:
        if not e.get("entity_id"):
            continue
        for v in idx.visits(day, e["entity_id"]):
            if v["start"] <= e["ts"] <= (v["last_seen"] or v["start"]):
                k = known.get(v["start"])
                hit = [a for a in alerts if a["entity_id"] == e["entity_id"]
                       and v["start"] <= a["first_ts"] <= (v["last_seen"] or v["start"])]
                if k:
                    name = re.sub(r"^Known(?: vehicle)?: ", "", k).split(" (")[0].split(" at ")[0]
                    out[id(e)] = f"  ✔ known: {name}"
                elif hit:
                    out[id(e)] = f"  ⚠ {hit[0]['alert_id']} {hit[0]['level']}: not a known match"
                break
    return out


def _fmt_det(r: dict) -> str:
    zone = ZONES.get(r["zone"], {}).get("label", r["zone"])
    act = f", {r['action'].replace('_', ' ')}" if r.get("action") else ""
    return f"{r['ts'][11:16]}  {r['label']} at {zone}{act}  [{r['record_id']}]"


def answer(idx: Index, day: str, question: str, max_rows: int = 12) -> Answer:
    q = question.strip()
    low = q.lower()
    ranges = parse_time_range(q)
    kinds = parse_kinds(q)
    zone = parse_zone(q)
    ent = match_entity(idx, day, q)
    filters = {"time": ranges, "kinds": kinds, "zone": zone, "entity": ent["label"] if ent else None}

    # --- intents that summarise rather than list ------------------------------------------
    if re.search(r"\b(alerts?|worry|threats?|incidents?|alarms?|concern|dangerous|suspicious)\b", low):
        rows = idx.alerts(day)
        if not rows:
            return Answer("No alerts on record for this day.", intent="alerts", filters=filters)
        frames = [o["record_id"] for a in rows for o in a["observed"][:2]]
        lines = [f"{a['first_ts'][11:16]}  [{a['level']}] {a['title']}  ({a['confidence']} confidence; "
                 f"evidence {', '.join(o['record_id'] for o in a['observed'][:3])})" for a in rows]
        return Answer(f"{len(rows)} alerts today:\n" + "\n".join(lines), frames, rows, "alerts", filters)

    if re.search(r"\b(what (objects|things)|what did (you|the drone) see|what was (in|seen)|"
                 r"list (everything|all objects)|which objects|what appeared)\b", low):
        rows = idx.entities(day)
        if not rows:
            return Answer("No record of any object today.", intent="objects", filters=filters)
        lines = []
        frames = []
        for e in rows:
            vs = idx.visits(day, e["entity_id"])
            frames += [vs[0]["frames"][0]] if vs and vs[0]["frames"] else []
            lines.append(f"{e['label']} ({e['kind']}): {e['visits']} visit(s), first seen {e['first_seen'][11:16]}"
                         f"  [{vs[0]['frames'][0] if vs and vs[0]['frames'] else '-'}]")
        return Answer(f"{len(rows)} distinct objects were seen today:\n" + "\n".join(lines), frames, rows,
                      "objects", filters)

    if ent and re.search(r"\b(how many times|how often|how many visits|enter(ed)?|visits?|came|come back)\b", low):
        vs = idx.visits(day, ent["entity_id"])
        frames = [v["frames"][0] for v in vs if v["frames"]]
        lines = [f"visit {v['n']}: first seen {v['start'][11:16]} at "
                 f"{ZONES.get(v['zones'][0], {}).get('label', v['zones'][0])}, last seen {v['last_seen'][11:16]}"
                 f"  [{v['frames'][0]}]" for v in vs]
        return Answer(f"The {ent['label']} was seen on {len(vs)} separate visit(s) today:\n" + "\n".join(lines),
                      frames, vs, "entity_visits", filters)

    if re.search(r"\b(summary|summarise|summarize|overview|what happened today)\b", low) and not (ranges or kinds or zone):
        s = idx.stats(day)
        al = idx.alerts(day)
        top = "; ".join(f"{a['title']} [{a['level']}]" for a in al[:3]) or "none"
        return Answer(f"{s['frames']} frames, {s['frames_with_objects']} with objects, {s['entities']} distinct "
                      f"objects tracked, {s['alerts']} alerts. Main alerts: {top}.",
                      [o["record_id"] for a in al[:3] for o in a["observed"][:1]], al, "summary", filters)

    # --- default: list matching detections --------------------------------------------------
    if not (ranges or kinds or zone or ent):
        words = [w for w in re.findall(r"[a-z0-9\-]+", low) if len(w) > 3 and w not in
                 ("show", "what", "when", "where", "were", "there", "which", "about", "with", "today", "happened")]
        hits = idx.search(day, " ".join(words[:3])) if words else []
        if not hits:
            return Answer("No record matching that question in today's index. Try naming an object (truck, "
                          "person), a zone (main gate) or a time (between 23:00 and 01:00).", intent="no_record",
                          filters=filters)
        frames = [h["record_id"] for h in hits]
        lines = [f"{h['ts'][11:16]}  {h['description']}  [{h['record_id']}]" for h in hits[:max_rows]]
        return Answer(f"{len(hits)} frames mention that:\n" + "\n".join(lines), frames, hits, "search", filters)

    rows: list[dict] = []
    for start, end in (ranges or [("00:00", "23:59:59")]):
        rows += idx.detections(day, kind=kinds, start=start, end=end, zone=zone,
                               entity_id=ent["entity_id"] if ent else None)
    if not rows:
        return Answer("No record of that in today's index.", intent="no_record", filters=filters)
    # Collapse consecutive frames of the same entity in the same zone (<= 2 min apart) into events.
    import datetime as _dt
    events, last = [], {}
    for r in rows:
        key = r["entity_id"]
        prev = last.get(key)
        gap = (_dt.datetime.fromisoformat(r["ts"]) - _dt.datetime.fromisoformat(prev["_end"])).total_seconds() \
            if prev else None
        if prev and r["zone"] == prev["zone"] and 0 <= gap <= 120:
            prev["_end"] = r["ts"]
            prev["_n"] += 1
            continue
        r = dict(r, _end=r["ts"], _n=1)
        events.append(r)
        last[key] = r
    frames = [r["record_id"] for r in rows]
    what = ", ".join(kinds) if kinds else (ent["label"] if ent else "objects")
    status = _visit_status(idx, day, events)
    lines = [_fmt_det(e) + (f" (+{e['_n'] - 1} more frames to {e['_end'][11:16]})" if e["_n"] > 1 else "")
             + status.get(id(e), "") for e in events[:max_rows]]
    more = f"\n...and {len(events) - max_rows} more" if len(events) > max_rows else ""
    linked = ""
    if ent:
        al = [a for a in idx.alerts(day) if a["entity_id"] == ent["entity_id"]]
        if al:
            linked = "\nLinked alerts: " + "; ".join(f"{a['alert_id']} [{a['level']}] {a['title']}" for a in al)
    return Answer(f"{len(events)} {what} event(s), {len(rows)} frames:\n" + "\n".join(lines) + more + linked,
                  frames, rows, "list", filters)
