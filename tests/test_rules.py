"""Block 5 checks: alerts the brief and the Block 1 design require."""
import json
from pathlib import Path

import pytest

from agent.evaluate_alerts import match
from agent.pipeline import default_baseline, load, run_day

DATA = Path(__file__).parent.parent / "data"


@pytest.fixture(scope="module")
def incident():
    return run_day(load("incident_day.json"), default_baseline())


def find(res, rule):
    return [i for i in res.engine.incidents if rule in i.rules]


def test_alert_raised_at_midnight_for_loiterer(incident):
    """The brief's own example: 'Person loitering at main gate, 00:01'."""
    a = find(incident, "R2")[0]
    assert a.title == "Person loitering at main gate, 00:01" and a.level == "High"


def test_loiterer_is_one_growing_alert_not_many(incident):
    loiter = [i for i in incident.engine.incidents if i.entity_label == "person in grey hoodie"]
    assert len(loiter) == 1 and set(loiter[0].rules) == {"R1", "R2", "R4"}


def test_known_guard_is_logged_not_alerted(incident):
    known = [x for x in incident.engine.info if x["kind"] == "known" and "Night guard" in x["text"]]
    assert [x["time"] for x in known] == ["03:06", "23:16"]


def test_fake_guard_is_not_treated_as_known(incident):
    fake = [i for i in incident.engine.incidents if i.first_ts.endswith("01:07:00")][0]
    assert fake.level == "High" and any("NOT treated as known" in n for n in fake.notes)


def test_repeat_unknown_vehicle(incident):
    a = find(incident, "R3")[0]
    assert "Blue Ford F150 back for visit 2" in a.title and a.observed[0]["text"].startswith("09:06 first visit")


def test_drone_safety_and_coverage_gap(incident):
    assert find(incident, "R6")[0].title.startswith("Drone battery low")
    assert any("Telemetry lost" in i.title for i in find(incident, "R6"))
    assert find(incident, "R9")[0].level == "Medium"


def test_gate_open_at_night_is_critical(incident):
    assert find(incident, "R7")[0].level == "Critical"


def test_every_alert_has_evidence_confidence_and_action(incident):
    for i in incident.engine.incidents:
        assert i.observed and i.inferred and i.actions and i.confidence in ("high", "moderate", "low")


def test_incident_day_matches_ground_truth(incident):
    truth = json.loads((DATA / "ground_truth_incident.json").read_text())
    m = match(truth["expected_alerts"], incident.engine.incidents)
    assert m["found"] == m["expected"] and m["level_ok"] == m["expected"] and not m["extras"]


def test_heldout_day_finds_all_expected_alerts():
    res = run_day(load("heldout_day.json"), default_baseline())
    truth = json.loads((DATA / "ground_truth_heldout.json").read_text())
    m = match(truth["expected_alerts"], res.engine.incidents)
    assert m["found"] == m["expected"]


def test_normal_days_raise_no_false_alarms():
    """Leave-one-out: each normal day judged against a baseline built from the other 6."""
    from agent.baseline import normal_day_files
    for f in normal_day_files():
        day = f.split("/")[-1][:-5]
        res = run_day(load(f"normal/{day}.json"), default_baseline(exclude=day))
        assert res.engine.alerts == [], (day, [a.title for a in res.engine.alerts])
