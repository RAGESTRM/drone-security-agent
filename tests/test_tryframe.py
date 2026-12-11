"""Try a frame: the real agent on a typed frame (no network; Gemini is faked)."""

import pytest

from agent.perception import LLMParser
from agent.pipeline import default_baseline
from agent.tryframe import run_frame

FAKE_TWO_PEOPLE = '[{"record_id": "U0001", "detections": [{"kind": "person", "action": "standing"}, {"kind": "person"}]}]'


@pytest.fixture(scope="module")
def base():
    return default_baseline()


def test_intruder_at_night_raises_high_alert(base):
    r = run_frame("backyard", "02:10", "man in black hoodie crouching by the wall", 0.5, base, use_llm=False)
    assert [a["level"] for a in r["alerts"]] == ["High"] and "R4" in r["alerts"][0]["rules"]
    assert not r["escalated"]                                   # rules read it: no Gemini call


def test_staying_longer_adds_loitering_to_the_same_alert(base):
    short = run_frame("backyard", "02:10", "man in black hoodie crouching by the wall", 0.5, base, use_llm=False)
    long = run_frame("backyard", "02:10", "man in black hoodie crouching by the wall", 5, base, use_llm=False)
    assert "R2" not in short["alerts"][0]["rules"] and "R2" in long["alerts"][0]["rules"]
    assert len(long["alerts"]) == 1                             # one growing alert, not ten copies


def test_gate_open_at_night_is_critical(base):
    r = run_frame("main_gate", "23:40", "gate left wide open, no one around", 0.5, base, use_llm=False)
    assert r["alerts"][0]["level"] == "Critical"


def test_guard_on_schedule_is_logged_not_alerted(base):
    r = run_frame("perimeter_fence", "23:10", "guard in high-vis vest walking along the fence", 1, base, use_llm=False)
    assert not r["alerts"] and any("Night guard" in i["text"] for i in r["info"])


def test_guard_at_wrong_hour_alerts(base):
    r = run_frame("perimeter_fence", "01:30", "guard in high-vis vest walking along the fence", 1, base, use_llm=False)
    assert r["alerts"] and r["alerts"][0]["level"] == "High"


def test_unreadable_text_without_gemini_is_flagged_uncertain(base):
    r = run_frame("backyard", "01:00", "do bande diwar ke paas khade hai", 0.5, base, use_llm=False)
    assert r["uncertain"] and not r["alerts"]                   # never silently "nothing happened"


def test_gemini_reads_what_the_rules_cannot_once(base):
    calls = []
    fake = LLMParser(caller=lambda p: calls.append(p) or FAKE_TWO_PEOPLE)
    r = run_frame("backyard", "01:00", "do bande diwar ke paas khade hai", 3, base, llm=fake)
    assert r["llm_used"] and len(calls) == 1                    # 6 frames, one Gemini call
    assert [d.parser for d in r["detections"]] == ["llm", "llm"]
    assert r["alerts"] and r["alerts"][0]["confidence"] != "high"   # model-read evidence is graded down


def test_gemini_reply_in_fences_is_parsed_and_unknown_kinds_dropped():
    fake = LLMParser(caller=lambda p: '```json\n[{"record_id": "U0001", "detections": '
                                      '[{"kind": "person"}, {"kind": "ghost"}]}]\n```')
    got = fake.parse_many([{"record_id": "U0001", "ts": "2026-12-10T01:00:00", "zone": "backyard",
                            "description": "koi hai"}])
    assert [d.kind for d in got["U0001"]] == ["person"]
