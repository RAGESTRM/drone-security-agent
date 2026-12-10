"""Block 7 checks: thresholds at their exact edges, and messy or broken input."""
import datetime as dt

from agent.perception import HybridParser
from agent.pipeline import run_day
from agent.rules import is_night


class NoLLM:
    def available(self):
        return False


def frames(zone, start, minutes, text, step_s=30, day="2026-12-10"):
    t0 = dt.datetime.fromisoformat(f"{day}T{start}:00")
    out, n = [], int(minutes * 60 / step_s) + 1
    for i in range(n):
        t = t0 + dt.timedelta(seconds=i * step_s)
        out.append({"record_id": f"F{start.replace(':', '')}{i:03d}", "type": "frame", "day": day,
                    "ts": t.isoformat(), "mode": "TRACK", "zone": zone, "lat": 18.5, "lon": 73.8,
                    "alt_m": 18.0, "battery_pct": 80.0, "description": f"{zone}: {text}"})
    return out


def alerts(records):
    return run_day(records, baseline=None, parser=HybridParser(llm=NoLLM())).engine.alerts


def test_night_starts_at_2200_not_2159():
    assert not is_night("2026-12-10T21:59:00") and is_night("2026-12-10T22:00:00")
    assert is_night("2026-12-10T04:59:00") and not is_night("2026-12-10T05:01:00")


def test_loitering_needs_three_minutes_not_two():
    two = alerts(frames("main_gate", "00:10", 2.0, "person in grey hoodie standing near the gate"))
    three = alerts(frames("main_gate", "00:10", 3.0, "person in grey hoodie standing near the gate"))
    assert not any("R2" in a.rules for a in two)        # 2 min: night person (R1) only
    assert any("R2" in a.rules for a in three)          # 3 min: loitering


def test_person_at_2159_is_not_a_night_alert():
    assert alerts(frames("driveway", "21:58", 0.5, "person in grey hoodie walking")) == []
    assert alerts(frames("driveway", "22:00", 0.5, "person in grey hoodie walking"))


def test_package_needs_ten_minutes_unattended():
    nine = alerts(frames("front_door", "15:00", 9, "cardboard package left on the doorstep", step_s=60))
    ten = alerts(frames("front_door", "15:00", 10, "cardboard package left on the doorstep", step_s=60))
    assert not nine and any("R5" in a.rules for a in ten)


def test_unknown_object_words_are_flagged_not_dropped():
    recs = frames("garage", "14:00", 0, "strange humming metal crate rolling slowly")
    res = run_day(recs, baseline=None, parser=HybridParser(llm=NoLLM()))
    assert any(x["kind"] == "uncertain" for x in res.engine.info)


def test_missing_telemetry_fields_do_not_crash():
    recs = frames("parking", "10:00", 1, "white Toyota Innova parked", step_s=60)
    for r in recs:
        r.pop("battery_pct")
        r["lat"] = None
    res = run_day(recs, baseline=None, parser=HybridParser(llm=NoLLM()))
    assert res.tracker.entities          # still perceived and tracked
