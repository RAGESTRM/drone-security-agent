"""Normal-activity baseline for rule R8: what usually happens where, and when.

Built from the 7 normal days: for every zone, object group and hour of the day, how many
visits started there. A new visit is "unusual" if nothing of that group was ever seen in
that zone within +/- 2 hours on any normal day.

Reviewer note (for the report): the normal days are simulated by the same author, so the
baseline partly learns that author's assumptions about routine. Seven days is also too few
for weekly or monthly patterns. A real deployment would learn from weeks of real footage.
"""

from __future__ import annotations

import json
from collections import Counter

from .perception import RuleParser
from .simulator import ROOT
from .tracker import Tracker

GROUP = {"car": "vehicle", "truck": "vehicle", "van": "vehicle", "bike": "vehicle",
         "person": "person", "animal": "animal", "package": "object", "bag": "object"}


class Baseline:
    def __init__(self, counts: Counter, n_days: int):
        self.counts = counts          # (zone, group, hour) -> visits started
        self.n_days = n_days

    @classmethod
    def from_days(cls, day_files: list[str], exclude: str | None = None) -> "Baseline":
        counts: Counter = Counter()
        used = 0
        parser = RuleParser()
        for f in day_files:
            if exclude and exclude in f:
                continue
            recs = json.loads((ROOT / f).read_text())
            tr = Tracker()
            for r in recs:
                for ev in tr.update(r, parser.parse(r) if r["type"] == "frame" else []):
                    if ev.type == "visit_start" and ev.entity.kind in GROUP:
                        counts[(ev.zone, GROUP[ev.entity.kind], int(ev.ts[11:13]))] += 1
            used += 1
        return cls(counts, used)

    def count_near(self, zone: str, kind: str, hour: int, window: int = 2) -> int:
        group = GROUP.get(kind)
        if group is None:
            return -1   # not tracked by the baseline
        return sum(self.counts[(zone, group, (hour + d) % 24)] for d in range(-window, window + 1))

    def to_rows(self) -> list[dict]:
        return [{"zone": z, "group": g, "hour": h, "visits": c} for (z, g, h), c in sorted(self.counts.items())]


def normal_day_files() -> list[str]:
    return sorted(f"data/normal/{p.name}" for p in (ROOT / "data" / "normal").glob("*.json"))
