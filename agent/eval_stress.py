"""Stress test: score perception on wording written by a different author (Gemini).

Round 1 (stress_paraphrased.json): Gemini rewrote 53 frames as a night-shift operator.
    The rule parser dropped to recall 0.79. Its failures were then fixed: this round is now
    part of the TUNING data and can no longer measure anything honestly.
Round 2 (stress_round2.json): a FRESH rewrite in a different style, made after the fixes.
    This is the honest after-fix measurement.

For the hybrid parser, the clauses the rules can't explain are written to an AI Studio
prompt (stress_round2_llm_prompt.txt). Gemini's reply (stress_round2_llm.json) is then
merged in to score rules + LLM together.

Run:  python -m agent.eval_stress [round file] [llm reply file]
"""

from __future__ import annotations

import json
import sys

from .eval_perception import score
from .perception import Detection, LLMParser, RuleParser
from .simulator import ROOT

STRESS = ROOT / "data" / "stress"


def _rec(sid: str, text: str) -> dict:
    # Zone is unknown in the stress set, except that gate lines came from the main gate.
    return {"record_id": sid, "ts": "", "zone": None, "description": text}


def main() -> None:
    round_file = sys.argv[1] if len(sys.argv) > 1 else "stress_paraphrased.json"
    llm_file = sys.argv[2] if len(sys.argv) > 2 else None
    labels = json.loads((STRESS / "stress_labels.json").read_text())
    zones = json.loads((STRESS / "stress_zones.json").read_text())
    texts = {x["id"]: x["text"] for x in json.loads((STRESS / round_file).read_text())}
    parser = RuleParser()

    preds, unexplained = {}, {}
    for sid, t in texts.items():
        r = _rec(sid, t)
        r["zone"] = zones.get(sid)
        dets, unk = parser.explain(r)
        preds[sid] = dets
        if unk:
            unexplained[sid] = t
    table, errors = score(preds, labels)
    a = table["ALL"]
    print(f"rules only   precision {a['precision']}  recall {a['recall']}  "
          f"(TP {a['tp']}, FP {a['fp']}, FN {a['fn']})")
    print(f"escalated to LLM: {len(unexplained)} of {len(texts)} lines -> {sorted(unexplained)}")
    for e in errors:
        print(f"  miss/err {e['record_id']}: gold {e['gold']} pred {e['pred']} | {texts[e['record_id']]}")

    stem = round_file.replace(".json", "")
    if unexplained:
        lines = "\n".join(f"{sid} [{(zones.get(sid) or 'unknown').replace('_', ' ')}]: {t}"
                          for sid, t in sorted(unexplained.items()))
        (STRESS / f"{stem}_llm_prompt.txt").write_text(
            LLMParser.PROMPT.replace("record_id", "id") + lines + "\n")

    result = {"rules": {"by_kind": table, "errors": errors, "escalated": sorted(unexplained)}}
    if llm_file:
        reply = json.loads((STRESS / llm_file).read_text())
        hybrid = dict(preds)
        for item in reply:
            sid = item.get("id") or item.get("record_id")
            if sid in unexplained:
                hybrid[sid] = [Detection(record_id=sid, ts="", zone=None, kind=d.get("kind", "unknown"),
                                         label=d.get("kind", ""), parser="llm")
                               for d in item.get("detections", [])]
        table_h, errors_h = score(hybrid, labels)
        h = table_h["ALL"]
        print(f"rules + LLM  precision {h['precision']}  recall {h['recall']}  "
              f"(TP {h['tp']}, FP {h['fp']}, FN {h['fn']})")
        for e in errors_h:
            print(f"  hybrid err {e['record_id']}: gold {e['gold']} pred {e['pred']} | {texts[e['record_id']]}")
        result["hybrid"] = {"by_kind": table_h, "errors": errors_h}
    (STRESS / f"{stem}_results.json").write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
