"""Gemini-backed answers for questions the keyword router can't map (Block 10, optional).

Order of work for every question:
  1. The keyword router answers first. If it understood the question, that answer is used:
     it is free, instant and exact.
  2. Only if the router found nothing structured ("no_record" or a plain text search), the
     agent gathers context from the index (alerts, entities, the day's log, matching frames,
     each line tagged with its frame ID) and asks Gemini to answer FROM THAT CONTEXT ONLY.
  3. The reply is checked before it is shown (item E): it must cite frame IDs, and every
     cited ID must exist in the context it was given. Otherwise it is rejected and the
     router's answer is shown instead. So Gemini can phrase an answer, but it cannot invent
     an event.

Any failure (no key, rate limit, network, bad reply) falls back to the router silently.
"""

from __future__ import annotations

import os
import re

from .index import Index
from .qa import Answer, answer

PROMPT = """You are the analyst for a drone security system watching one property.
Answer the operator's question using ONLY the context lines below. Each line ends with the
frame ID it comes from, in square brackets. Rules:
- Cite the frame IDs that support each point, in square brackets, e.g. [F0447].
- If the context does not contain the answer, reply exactly: No record of that in today's index.
- DOCK lines are charging periods. The camera records nothing while docked, so never say
  "nothing happened" then: say the drone was docked and could not see.
- Lead with anything unusual: a DOCK marked UNUSUAL, or an alert raised during a dock.
  Sum up the routine docks in one sentence (how many, usual length) and cite at most two.
- Do not guess, do not add events, keep it under 120 words, plain text.

Context for {day}:
{context}

Question: {question}
Answer:"""

_ID = re.compile(r"\b[FT]\d{4}\b")


def _key() -> str | None:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        try:
            import streamlit as st
            key = st.secrets.get("GEMINI_API_KEY")
        except Exception:
            key = None
    return key


def _minutes(a: str, b: str) -> float:
    from datetime import datetime
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60


def build_context(idx: Index, day: str, question: str, max_lines: int = 70) -> tuple[str, set[str]]:
    lines: list[str] = []
    for a in idx.alerts(day):
        ids = ", ".join(o["record_id"] for o in a["observed"][:3])
        lines.append(f"ALERT {a['level']} {a['first_ts'][11:16]}: {a['title']} ({a['confidence']} confidence) [{ids}]")
    docks = [d for d in idx.docks(day) if not d["end"] or _minutes(d["start"], d["end"]) >= 5]
    lengths = sorted(_minutes(d["start"], d["end"]) for d in docks if d["end"])  # <5 min = startup record
    usual = lengths[len(lengths) // 2] if lengths else 0
    day_alerts = idx.alerts(day)
    for d in docks:
        mins = _minutes(d["start"], d["end"]) if d["end"] else None
        end = d["end"][11:16] if d["end"] else "end of day"
        odd = []
        if d["battery_start"] is not None and d["battery_start"] < 30:
            odd.append(f"early return on low battery ({d['battery_start']:.0f}%)")
        if mins is not None and mins > usual + 10:
            odd.append(f"{mins:.0f} min, usual is {usual:.0f} min")
        during = [a for a in day_alerts if d["start"][11:16] <= a["first_ts"][11:16] <= end]
        odd += [f"alert during dock: {a['title']} [{a['observed'][0]['record_id']}]" for a in during if a["observed"]]
        tag = "UNUSUAL: " + "; ".join(odd) + ". " if odd else ""
        after = (f" First frame after: {d['next_zone']}, {d['next_description'][:60]} [{d['next_frame']}]"
                 if d["next_frame"] and odd else "")    # routine docks carry one ID only, so IDs don't get blended
        lines.append(f"DOCK {d['start'][11:16]}-{end}: {tag}Drone docked and charging, camera off "
                     f"[{d['record_id']}].{after}")
    for e in idx.entities(day):
        vs = idx.visits(day, e["entity_id"])
        first = vs[0]["frames"][0] if vs and vs[0]["frames"] else ""
        lines.append(f"ENTITY {e['label']} ({e['kind']}): {e['visits']} visit(s), first seen {e['first_seen'][11:16]}, "
                     f"last seen {e['last_seen'][11:16]} [{first}]")
    for l in idx.logs(day, kinds=["visit_start", "known", "vehicle", "uncertain"]):
        lines.append(f"LOG {l['ts'][11:16]}: {l['text']} [{l['record_id']}]")
    words = [w for w in re.findall(r"[a-z0-9\-]+", question.lower()) if len(w) > 3]
    for h in (idx.search(day, " ".join(words[:2])) if words else [])[:20]:
        lines.append(f"FRAME {h['ts'][11:16]} {h['zone']}: {h['description']} [{h['record_id']}]")
    lines = lines[:max_lines]
    ids = set(_ID.findall("\n".join(lines)))
    return "\n".join(lines), ids


# Thinking models default to a high thinking effort, which made replies take over 40 s.
# Ask for low effort; if this model rejects the setting, retry without it and remember that.
_THINKING_VARIANTS = [{"thinkingConfig": {"thinkingLevel": "low"}}, {"thinkingConfig": {"thinkingBudget": 0}}, {}]
_working_variant: dict | None = None


def _setting(name: str, default: str = "") -> str:
    val = os.environ.get(name)
    if val:
        return val
    try:
        import streamlit as st
        return str(st.secrets.get(name, default))
    except Exception:
        return default


def _call_model(model: str, prompt: str) -> str:
    import requests

    global _working_variant
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    variants = [_working_variant] if _working_variant is not None else _THINKING_VARIANTS
    last = ""
    for extra in variants:
        cfg = {"temperature": 0, "maxOutputTokens": 4096, **extra}
        resp = requests.post(url, params={"key": _key()}, timeout=60,
                             json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg})
        if resp.status_code == 400 and "think" in resp.text.lower():
            last = resp.text[:160]
            continue                      # this model doesn't accept that thinking setting: try the next
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:160]}")
        _working_variant = extra
        data = resp.json()
        cands = data.get("candidates") or []
        if not cands:
            raise RuntimeError(f"no candidates ({str(data.get('promptFeedback', ''))[:120]})")
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text.strip():
            raise RuntimeError(f"no text (finishReason {cands[0].get('finishReason')})")
        return text.strip()
    raise RuntimeError(f"rejected every thinking setting: {last}")


def call_gemini(prompt: str) -> str:
    """Main model first; on 'busy' errors (503/429) retry once, then try the backup models
    listed in GEMINI_FALLBACK_MODELS (comma-separated), e.g. a Flash or Lite model."""
    import time

    global _working_variant
    main = _setting("GEMINI_MODEL", "gemini-4-hydrogen")
    backups = [m.strip() for m in _setting("GEMINI_FALLBACK_MODELS").split(",") if m.strip()]
    errors = []
    for i, model in enumerate([main, main] + backups):
        if i == 1 and not (errors and ("503" in errors[-1] or "429" in errors[-1])):
            continue                      # retry the main model only after a 'busy' error
        if i == 1:
            time.sleep(2)
        if i >= 2:
            _working_variant = None       # a different model may need a different thinking setting
        try:
            return _call_model(model, prompt)
        except Exception as exc:
            errors.append(f"{model}: {exc}")
    raise RuntimeError(" | ".join(errors)[:400])


def _fallback(base: Answer, why: str) -> Answer:
    base.note = why
    return base


def llm_answer(idx: Index, day: str, question: str, caller=None) -> Answer:
    base = answer(idx, day, question)
    if base.intent not in ("no_record", "search"):
        base.note = "Answered by the keyword router (no Gemini call needed)."
        return base                                   # the router understood it: exact and free
    caller = caller or call_gemini
    if caller is call_gemini and not _key():
        return _fallback(base, "Gemini not used: no GEMINI_API_KEY found in the app's secrets.")
    context, ids = build_context(idx, day, question)
    try:
        text = caller(PROMPT.format(day=day, context=context, question=question))
    except Exception as exc:                          # rate limit, network, bad key: fail safe
        msg = str(exc).replace(_key() or "\u0000", "***")
        return _fallback(base, f"Gemini call failed, showing the router's answer instead: {msg[:220]}")
    if text.lower().startswith("no record"):
        return Answer("No record of that in today's index.", intent="no_record", filters=base.filters,
                      note="Gemini read the index context and found nothing relevant.")
    cited = _ID.findall(text)
    if not cited:
        return _fallback(base, "Gemini's answer cited no frame IDs, so it was rejected.")
    bad = [c for c in cited if c not in ids]
    repaired = False
    if bad:                                           # one repair attempt, telling Gemini exactly what was wrong
        fix = (PROMPT.format(day=day, context=context, question=question) + " " + text +
               f"\n\nCORRECTION: your answer cited {', '.join(bad[:5])}, which do not appear in the context. "
               "Rewrite the answer citing only IDs copied exactly from the context lines.\nAnswer:")
        try:
            text = caller(fix)
        except Exception as exc:
            return _fallback(base, f"Gemini cited IDs not in the context ({', '.join(bad[:5])}); the retry failed: "
                                   f"{str(exc).replace(_key() or chr(0), '***')[:160]}")
        cited = _ID.findall(text)
        still = [c for c in cited if c not in ids]
        if not cited or still:
            return _fallback(base, f"Gemini cited IDs not in the context ({', '.join((still or bad)[:5])}) twice, "
                                   "so the answer was rejected.")
        repaired = True
    return Answer(text, frames=list(dict.fromkeys(cited)), intent="llm", filters=base.filters,
                  note=("Phrased by Gemini from the index; every cited frame was checked"
                        + (f" (first draft cited {', '.join(bad[:3])}, which doesn't exist; corrected on retry)."
                           if repaired else ".")))
