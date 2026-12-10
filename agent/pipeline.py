"""The agent loop: for each incoming record, perceive -> remember -> judge.

    record (telemetry + frame text)
      -> perception  (rules, LLM fallback for unclear text)  -> detections
      -> tracker     (memory: entities, visits, dwell)        -> track events + context log
      -> rule engine (evidence-graded alerts, info log)       -> incidents
      -> index       (Block 6: everything stored, queryable)

Records are processed one at a time, in arrival order, exactly as a live feed would be.
Alerts therefore fire at the frame that triggers them, not after the day is over.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .baseline import Baseline, normal_day_files
from .perception import HybridParser
from .rules import RuleEngine
from .simulator import ROOT
from .tracker import Tracker


@dataclass
class DayResult:
    records: list[dict]
    detections: dict[str, list] = field(default_factory=dict)
    tracker: Tracker | None = None
    engine: RuleEngine | None = None
    uncertain: dict[str, list[str]] = field(default_factory=dict)
    escalated: list[str] = field(default_factory=list)


def run_day(records: list[dict], baseline: Baseline | None = None, parser=None) -> DayResult:
    parser = parser or HybridParser()
    # Perception can run per batch: the LLM fallback is called once for the unclear frames.
    detections = parser.parse_many(records)
    tracker, engine = Tracker(), RuleEngine(baseline)
    for rec in records:
        dets = detections.get(rec["record_id"], []) if rec["type"] == "frame" else []
        events = tracker.update(rec, dets)
        engine.process(rec, events)
    res = DayResult(records, detections, tracker, engine,
                    getattr(parser, "last_uncertain", {}), getattr(parser, "last_escalated", []))
    for rid, clauses in res.uncertain.items():
        rec = next(r for r in records if r["record_id"] == rid)
        engine.info.append({"ts": rec["ts"], "time": rec["ts"][11:16], "record_id": rid, "kind": "uncertain",
                            "text": "Frame not understood, needs a human look: '" + "; ".join(clauses) + "'"})
    return res


def load(name: str) -> list[dict]:
    return json.loads((ROOT / "data" / name).read_text())


def default_baseline(exclude: str | None = None) -> Baseline:
    return Baseline.from_days(normal_day_files(), exclude=exclude)
