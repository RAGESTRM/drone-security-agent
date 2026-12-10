"""Block 4 checks: the tracker remembers entities, counts visits and measures dwell time."""
import json
from pathlib import Path

import pytest

from agent.perception import RuleParser
from agent.tracker import Tracker

DATA = Path(__file__).parent.parent / "data"


def run(path):
    recs = json.loads((DATA / path).read_text())
    p, tr = RuleParser(), Tracker()
    for r in recs:
        tr.update(r, p.parse(r) if r["type"] == "frame" else [])
    return tr


@pytest.fixture(scope="module")
def incident():
    return run("incident_day.json")


def ent(tr, label):
    return next(e for e in tr.entities.values() if e.label == label)


def test_blue_f150_counted_as_two_visits(incident):
    f150 = ent(incident, "blue Ford F150")
    assert f150.n_visits == 2 and f150.visits[0].start.endswith("09:06:00")


def test_parked_car_survives_charging_breaks(incident):
    """The Innova is parked all day while the drone docks ~8 times: still ONE visit."""
    assert ent(incident, "white Toyota Innova").n_visits == 1


def test_loiterer_dwell_and_zone_change(incident):
    v = ent(incident, "person in grey hoodie").visits[0]
    assert v.zones == ["main_gate", "perimeter_fence"]
    log = [l["text"] for l in incident.log if l["entity"] == ent(incident, "person in grey hoodie").id]
    assert any("moved to perimeter fence, 00:09" in t for t in log)


def test_fake_guard_and_real_guard_are_separate_visits(incident):
    """Same clothing -> same entity (documented limitation), but separate visits for the rules."""
    g = ent(incident, "person in high-vis vest")
    assert [v.start[11:16] for v in g.visits] == ["01:07", "03:06", "23:16"]


def test_package_visit_ends_when_absence_is_seen(incident):
    pkg = next(e for e in incident.entities.values() if e.kind == "package")
    assert pkg.visits[0].end is not None and pkg.visits[0].duration_min() >= 10


def test_context_line_mentions_previous_visit(incident):
    lines = [l["text"] for l in incident.log if "Blue Ford F150 spotted" in l["text"]]
    assert lines[1].startswith("Blue Ford F150 spotted at parking, 14:25 (visit 2 today, last seen 09:15)")


def test_heldout_dzire_two_observable_visits():
    tr = run("heldout_day.json")
    assert ent(tr, "silver Maruti Dzire").n_visits == 2
