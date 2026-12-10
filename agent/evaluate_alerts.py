"""Score the whole agent's alerts against ground truth.

  * Incident day: did every expected alert fire, at the right level, in the right window?
  * Held-out day: same, on data the agent was never tuned on.
  * Normal days: every Medium-or-higher alert is a false alarm. The baseline used for each
    normal day is built from the OTHER 6 days (leave-one-out), so a day is never compared
    with itself.

Run:  python -m agent.evaluate_alerts
"""

from __future__ import annotations

import json

from .baseline import normal_day_files
from .pipeline import default_baseline, load, run_day
from .simulator import ROOT

LEVELS = ["Info", "Medium", "High", "Critical"]


def match(expected: list[dict], incidents: list) -> dict:
    used, rows = set(), []
    for e in expected:
        lo, hi = e["window"]
        hit = None
        for inc in incidents:
            if inc.id in used:
                continue
            times = [o["ts"][11:16] for o in inc.observed] + [inc.first_ts[11:16]]
            zones = {inc.zone} | {None}
            if set(inc.rules) & set(e["rules"]) and any(lo <= t <= hi for t in times) and \
                    (e["zone"] is None or e["zone"] == inc.zone or e["zone"] in zones):
                hit = inc
                break
        if hit:
            used.add(hit.id)
        rows.append({"expected": e["id"], "what": e["what"], "found": hit.id if hit else None,
                     "level_ok": bool(hit and hit.level == e["level"]),
                     "got_level": hit.level if hit else None, "want_level": e["level"],
                     "got_rules": hit.rules if hit else None})
    extras = [{"id": i.id, "level": i.level, "title": i.title, "rules": i.rules}
              for i in incidents if i.id not in used and i.level != "Info"]
    return {"rows": rows, "extras": extras,
            "found": sum(r["found"] is not None for r in rows), "expected": len(rows),
            "level_ok": sum(r["level_ok"] for r in rows)}


def main() -> None:
    out = {}
    base = default_baseline()
    for name, truth_file in [("incident_day", "ground_truth_incident.json"), ("heldout_day", "ground_truth_heldout.json")]:
        res = run_day(load(f"{name}.json"), base)
        truth = json.loads((ROOT / "data" / truth_file).read_text())
        m = match(truth["expected_alerts"], res.engine.incidents)
        out[name] = m
        print(f"\n{name}: {m['found']}/{m['expected']} expected alerts found, "
              f"{m['level_ok']} at the right level, {len(m['extras'])} extra alerts")
        for r in m["rows"]:
            flag = "OK " if r["found"] and r["level_ok"] else "LVL" if r["found"] else "MISS"
            print(f"  {flag} {r['expected']}: {r['what'][:70]}  -> {r['found']} {r['got_level']} {r['got_rules']}")
        for x in m["extras"]:
            print(f"  EXTRA {x['id']} {x['level']} {x['rules']}: {x['title']}")

    fps = {}
    for f in normal_day_files():
        day = f.split("/")[-1][:-5]
        res = run_day(load(f"normal/{day}.json"), default_baseline(exclude=day))
        alerts = [{"id": i.id, "level": i.level, "title": i.title, "rules": i.rules}
                  for i in res.engine.incidents if i.level != "Info"]
        fps[day] = alerts
    total = sum(len(v) for v in fps.values())
    print(f"\nnormal days: {total} false alarms across {len(fps)} days (leave-one-out baseline)")
    for d, a in fps.items():
        for x in a:
            print(f"  {d}: {x['level']} {x['rules']} {x['title']}")
    out["normal_days_false_alarms"] = fps
    (ROOT / "data" / "eval").mkdir(exist_ok=True)
    (ROOT / "data" / "eval" / "alert_results.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
