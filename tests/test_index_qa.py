"""Block 6 checks: the frame index answers by time and by object, and the question box cites
frame IDs or says 'no record' (item E)."""
import pytest

from agent.index import Index, build
from agent.pipeline import default_baseline, load, run_day
from agent.qa import answer

DAY = "2026-12-10"


@pytest.fixture(scope="module")
def idx(tmp_path_factory):
    db = tmp_path_factory.mktemp("idx") / "index.db"
    build(db, {DAY: run_day(load("incident_day.json"), default_baseline())})
    return Index(db)


def test_every_frame_is_indexed_with_timestamp(idx):
    frames = idx.frames(DAY)
    assert len(frames) == 1144 and all(f["ts"].startswith(DAY) for f in frames)


def test_query_by_object_show_all_truck_events(idx):
    rows = idx.detections(DAY, kind="truck")
    assert rows and {r["label"] for r in rows} == {"blue Ford F150"}


def test_query_by_time_range(idx):
    rows = idx.detections(DAY, start="00:00", end="00:15")
    assert rows and all("00:00:00" <= r["ts"][11:] <= "00:15:00" for r in rows)


def test_question_truck_events_cites_frames(idx):
    a = answer(idx, DAY, "show all truck events")
    assert a.frames and "blue Ford F150" in a.text and "[F" in a.text


def test_question_time_range_wraps_midnight(idx):
    a = answer(idx, DAY, "What happened between 23:00 and 01:00?")
    assert "grey hoodie" in a.text and "high-vis" in a.text


def test_question_how_many_times(idx):
    a = answer(idx, DAY, "How many times did the blue F150 enter?")
    assert "2 separate visit" in a.text


def test_question_what_objects(idx):
    """The brief's follow-up example."""
    a = answer(idx, DAY, "What objects were in the video?")
    assert "distinct objects" in a.text and "blue Ford F150" in a.text


def test_unknown_question_says_no_record(idx):
    a = answer(idx, DAY, "was there a helicopter")
    assert a.intent == "no_record" and not a.frames
