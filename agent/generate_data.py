"""Generate every simulated day and its ground truth into data/.

Run:  python -m agent.generate_data
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter

from .scenarios import NORMAL_DAYS, heldout_day, incident_day, normal_day
from .simulator import ROOT, simulate

DATA = ROOT / "data"


def _write(name: str, obj) -> str:
    path = DATA / name
    text = json.dumps(obj, indent=1)
    path.write_text(text)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def main() -> None:
    DATA.mkdir(exist_ok=True)
    (DATA / "normal").mkdir(exist_ok=True)

    scn, truth = incident_day()
    recs = simulate(scn)
    _write("incident_day.json", recs)
    _write("ground_truth_incident.json", truth)
    print(f"incident day   {scn.day}: {_summary(recs)}")

    for day in NORMAL_DAYS:
        recs_n = simulate(normal_day(day))
        _write(f"normal/{day.isoformat()}.json", recs_n)
        print(f"normal day     {day} {day.strftime('%a')}: {_summary(recs_n)}")

    scn_h, truth_h = heldout_day()
    recs_h = simulate(scn_h)
    digest = _write("heldout_day.json", recs_h)
    _write("ground_truth_heldout.json", truth_h)
    print(f"held-out day   {scn_h.day}: {_summary(recs_h)}  (sha256 {digest}, frozen)")

    # Answer labels for scoring perception: what was really in each frame.
    (DATA / "labels").mkdir(exist_ok=True)
    for name, scn_l in [("incident_day", incident_day()[0]), ("heldout_day", heldout_day()[0])] + \
                       [(f"normal_{d.isoformat()}", normal_day(d)) for d in NORMAL_DAYS]:
        labels = {r["record_id"]: r["_truth"] for r in simulate(scn_l, with_truth=True) if r["type"] == "frame"}
        _write(f"labels/{name}.json", labels)


def _summary(recs: list[dict]) -> str:
    frames = [r for r in recs if r["type"] == "frame"]
    modes = Counter(r["mode"] for r in frames)
    busy = sum(1 for r in frames if "clear" not in r["description"] and "no " not in r["description"]
               and "nothing" not in r["description"] and "empty" not in r["description"]
               and "normal" not in r["description"])
    return (f"{len(frames)} frames ({dict(modes)}), {len(recs) - len(frames)} docked heartbeats, "
            f"{busy} frames with something in view")


if __name__ == "__main__":
    main()
