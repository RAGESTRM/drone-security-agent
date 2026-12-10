"""Run the agent over every simulated day and write the frame index (data/index.db).

Run:  python -m agent.build_index
"""

from __future__ import annotations

from .baseline import normal_day_files
from .index import Index, build
from .pipeline import default_baseline, load, run_day
from .simulator import ROOT

DB = ROOT / "data" / "index.db"


def main() -> None:
    base = default_baseline()
    days = {
        "2026-12-10": run_day(load("incident_day.json"), base),
        "2026-12-11": run_day(load("heldout_day.json"), base),
    }
    for f in normal_day_files():
        d = f.split("/")[-1][:-5]
        days[d] = run_day(load(f"normal/{d}.json"), default_baseline(exclude=d))
    build(DB, dict(sorted(days.items())))
    idx = Index(DB)
    for d in idx.days():
        s = idx.stats(d)
        print(f"{d}: {s['frames']} frames, {s['frames_with_objects']} with objects, {s['entities']} entities, "
              f"{s['alerts']} alerts {s['levels']}")
    print(f"index written: {DB} ({DB.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
