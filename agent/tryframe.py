"""Try a frame: run the real agent on a frame description typed by a reviewer.

The same parser, tracker and rule engine as the nine stored days, on a tiny feed built from the
input. "Seen for N minutes" repeats the frame every 30 s (the drone's tracking rate), so rules
that need time, such as loitering, can fire. The frame is read once; repeats reuse the result,
so a run costs at most one Gemini call.

Rules that need a whole day of context (a repeat visit, an unattended package, a coverage gap)
cannot fire from one typed frame, and the page says so.
"""

from __future__ import annotations

import datetime as dt

from .baseline import Baseline
from .perception import Detection, HybridParser, LLMParser, RuleParser
from .rules import RuleEngine
from .simulator import ZONES
from .tracker import Tracker

TRY_DAY = "2026-12-10"   # a Thursday: weekday schedules for known entities apply


def build_records(zone: str, hhmm: str, text: str, minutes: float) -> list[dict]:
    n = max(1, int(round(minutes * 2)))
    t0 = dt.datetime.fromisoformat(f"{TRY_DAY}T{hhmm}:00")
    z = ZONES[zone]
    return [{"record_id": f"U{i + 1:04d}", "type": "frame", "day": TRY_DAY,
             "ts": (t0 + dt.timedelta(seconds=30 * i)).isoformat(timespec="seconds"),
             "mode": "TRACK" if n > 1 else "PATROL", "zone": zone, "lat": z["lat"], "lon": z["lon"],
             "alt_m": 18.0, "battery_pct": 80.0, "description": f"{z['label']}: {text.strip()}"}
            for i in range(n)]


class _ReadOnce:
    """Reads the first frame with the real parser, then reuses that reading for the repeats."""

    def __init__(self, inner):
        self.inner = inner
        self.last_escalated: list[str] = []
        self.last_uncertain: dict[str, list[str]] = {}

    def parse_many(self, recs: list[dict]) -> dict[str, list[Detection]]:
        first = recs[0]
        got = self.inner.parse_many([first]).get(first["record_id"], [])
        self.last_escalated = list(getattr(self.inner, "last_escalated", []))
        self.last_uncertain = dict(getattr(self.inner, "last_uncertain", {}))
        self.llm_error = getattr(self.inner, "llm_error", None)
        out = {}
        for r in recs:
            out[r["record_id"]] = [Detection(**{**d.__dict__, "record_id": r["record_id"], "ts": r["ts"]}) for d in got]
        return out


def run_frame(zone: str, hhmm: str, text: str, minutes: float = 0.5, baseline: Baseline | None = None,
              use_llm: bool = True, llm=None) -> dict:
    recs = build_records(zone, hhmm, text, minutes)
    rules_only = RuleParser()
    explained, unexplained = rules_only.explain(recs[0])
    inner = HybridParser(llm=llm if llm is not None else LLMParser())
    if not use_llm:
        inner.llm = None          # rules only: unclear clauses are flagged "uncertain", never guessed
    parser = _ReadOnce(inner)
    dets = parser.parse_many(recs)
    tracker, engine = Tracker(), RuleEngine(baseline)
    for r in recs:
        engine.process(r, tracker.update(r, dets[r["record_id"]]))
    first = dets[recs[0]["record_id"]]
    escalated = bool(parser.last_escalated)
    llm_used = escalated and any(d.parser == "llm" for d in first)
    return {
        "records": recs,
        "detections": first,
        "unexplained": unexplained,
        "escalated": escalated,
        "llm_used": llm_used,
        "uncertain": parser.last_uncertain.get(recs[0]["record_id"], []),
        "llm_error": parser.llm_error,
        "alerts": [dict(a.to_dict(), alert_id=a.id) for a in engine.alerts],
        "context": [dict(a.to_dict(), alert_id=a.id) for a in engine.context_items()],
        "info": list(engine.info),
        "log": list(tracker.log),
    }
