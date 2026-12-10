"""Block 3 checks: the rule parser handles negations, synonyms, make/model and hazards."""
from agent.perception import RuleParser

P = RuleParser()


def parse(text, zone="main_gate"):
    return P.parse({"record_id": "X", "ts": "2026-12-10T00:00:00", "zone": zone, "description": text})


def kinds(text):
    return [d.kind for d in parse(text)]


def test_negations_create_no_detections():
    for t in ["front door: no person visible, area quiet", "driveway: no vehicles or people present",
              "driveway empty, nobody around", "nothing moving at the backyard", "garage: clear, no activity"]:
        assert kinds(t) == [], t


def test_person_synonyms_and_vague_confidence():
    d = parse("backyard: someone crouched near the back wall")[0]
    assert d.kind == "person" and d.confidence < 1 and d.descriptor == "crouching"
    assert kinds("front door: delivery man dropping a box") == ["person"]   # the box is the object, not a 2nd detection


def test_make_model_beats_generic_noun():
    d = parse("garage: white Tata Ace mini truck parked")[0]
    assert d.kind == "van" and d.make == "tata" and d.action == "parked"
    d = parse("main gate: blue Ford F150 pickup entering through the gate")[0]
    assert d.kind == "truck" and d.label == "blue Ford F150" and d.action == "entering"


def test_high_vis_descriptor_is_normalised():
    for t in ["person in high-vis vest walking past the gate", "man wearing reflective vest standing still by the fence"]:
        assert parse(t)[0].descriptor == "high-vis"


def test_hazards_beat_negated_nouns():
    d = parse("main gate: main gate left open with no vehicle in sight")
    assert [x.condition for x in d] == ["gate_open"]
    assert parse("garage: grey smoke coming out from the garage roof")[0].condition == "smoke"


def test_two_actors_in_one_frame():
    assert kinds("parking: white Toyota Innova parked; silver Dzire parked") == ["car", "car"]


def test_two_objects_joined_by_and():
    d = parse("parking: White Innova and silver Dzire parked")
    assert [x.kind for x in d] == ["car", "car"] and all(x.action == "parked" for x in d)


def test_gate_open_uses_telemetry_zone():
    assert [x.condition for x in parse("Left wide open, no vehicles around", zone="main_gate")] == ["gate_open"]
    assert parse("Left wide open, no vehicles around", zone="garage") == []   # not a gate: stays unexplained


def test_unexplained_clauses_are_flagged_not_dropped():
    from agent.perception import RuleParser
    dets, unk = RuleParser().explain({"record_id": "X", "ts": "", "zone": "garage",
                                      "description": "Left wide open, no vehicles around"})
    assert dets == [] and unk == ["Left wide open, no vehicles around"]
    dets, unk = RuleParser().explain({"record_id": "X", "ts": "", "zone": "garage",
                                      "description": "All quiet, nothing moving."})
    assert dets == [] and unk == []


class FakeLLM:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    def available(self):
        return True

    def parse_many(self, recs):
        self.calls.append([r["record_id"] for r in recs])
        if self.fail:
            raise RuntimeError("429 rate limit")
        from agent.perception import Detection
        return {r["record_id"]: [Detection(record_id=r["record_id"], ts=r["ts"], zone=r["zone"],
                                           kind="person", label="person (high-vis)", descriptor="high-vis")]
                for r in recs}


def _frames():
    mk = lambda i, t: {"type": "frame", "record_id": f"F{i}", "ts": "", "zone": "perimeter_fence", "description": t}
    return [mk(1, "All clear, nothing happening."), mk(2, "White Toyota Innova sitting parked."),
            mk(3, "Bloke in a fluorescent tabard loitering about.")]


def test_hybrid_sends_only_unexplained_frames_to_llm():
    from agent.perception import HybridParser
    llm = FakeLLM()
    hp = HybridParser(llm=llm)
    out = hp.parse_many(_frames())
    assert llm.calls == [["F3"]]                          # 1 of 3 frames escalated
    assert out["F3"][0].parser == "llm" and out["F2"][0].parser == "rules" and out["F1"] == []


def test_hybrid_fails_safe_when_llm_errors():
    from agent.perception import HybridParser
    hp = HybridParser(llm=FakeLLM(fail=True))
    out = hp.parse_many(_frames())
    assert out["F3"] == [] and "F3" in hp.last_uncertain   # flagged as uncertain, not silently "nothing"


def test_partly_understood_clause_is_escalated():
    from agent.perception import RuleParser
    dets, unk = RuleParser().explain({"record_id": "X", "ts": "", "zone": "parking",
                                      "description": "white Innova n silver Dzire dono khadi h"})
    assert len(dets) == 1 and unk   # found 1 car but sees 2 colours: re-read by the LLM
