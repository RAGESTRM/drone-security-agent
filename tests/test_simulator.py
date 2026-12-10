"""Block 2 checks: the simulator is deterministic and the incident day contains its cases."""
import json

from agent.scenarios import heldout_day, incident_day
from agent.simulator import simulate


def test_same_input_same_stream():
    scn, _ = incident_day()
    assert simulate(scn) == simulate(incident_day()[0])


def test_loiterer_is_tracked_from_0001():
    recs = simulate(incident_day()[0])
    first = next(r for r in recs if r["type"] == "frame")
    assert first["ts"].endswith("00:01:00") and first["mode"] == "TRACK"
    assert "grey hoodie" in first["description"]


def test_low_battery_forces_return_and_long_charge():
    recs = simulate(incident_day()[0])
    rtd = [r for r in recs if r.get("mode") == "RTD"]
    assert len(rtd) == 1 and rtd[0]["battery_pct"] < 25
    i = recs.index(rtd[0])
    next_frame = next(r for r in recs[i + 1:] if r["type"] == "frame")
    gap_min = (int(next_frame["ts"][11:13]) * 60 + int(next_frame["ts"][14:16])) - \
              (int(rtd[0]["ts"][11:13]) * 60 + int(rtd[0]["ts"][14:16]))
    assert gap_min > 30          # long enough to trigger the R9 coverage-gap rule


def test_telemetry_dropout_frames_lose_gps_and_battery():
    recs = simulate(incident_day()[0])
    lost = [r for r in recs if r["type"] == "frame" and r["battery_pct"] is None]
    assert len(lost) == 3 and all(r["lat"] is None for r in lost)


def test_heldout_day_is_frozen():
    """The held-out file on disk must match a fresh simulation, byte for byte."""
    from pathlib import Path
    on_disk = json.loads((Path(__file__).parent.parent / "data" / "heldout_day.json").read_text())
    assert on_disk == simulate(heldout_day()[0])
