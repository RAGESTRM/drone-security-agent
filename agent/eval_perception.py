"""Score perception against the answer labels: precision and recall per object kind.

  precision = of the things the parser reported, how many were really there
              (low precision -> false alarms downstream)
  recall    = of the things really there, how many the parser found
              (low recall -> missed events downstream)

Run:  python -m agent.eval_perception            (rule parser)
      python -m agent.eval_perception --llm      (also the Gemini parser, needs GEMINI_API_KEY)
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict

from .perception import KINDS, LLMParser, RuleParser
from .scenarios import NORMAL_DAYS
from .simulator import ROOT

DATA = ROOT / "data"
SETS = {
    "incident (tuned)": ["incident_day"],
    "normal x7": [f"normal_{d.isoformat()}" for d in NORMAL_DAYS],
    "held-out (frozen)": ["heldout_day"],
}


def _load(name: str):
    path = DATA / ("normal/" + name[7:] + ".json" if name.startswith("normal_") else name + ".json")
    return json.loads(path.read_text()), json.loads((DATA / "labels" / f"{name}.json").read_text())


def score(pred_by_id: dict[str, list], labels: dict[str, list]) -> tuple[dict, list]:
    tp, fp, fn = Counter(), Counter(), Counter()
    errors = []
    for rid, gold in labels.items():
        g = Counter(x["kind"] for x in gold)
        p = Counter(d.kind for d in pred_by_id.get(rid, []))
        for k in set(g) | set(p):
            hit = min(g[k], p[k])
            tp[k] += hit
            fp[k] += p[k] - hit
            fn[k] += g[k] - hit
        if g != p:
            errors.append({"record_id": rid, "gold": dict(g), "pred": dict(p)})
    table = {}
    for k in KINDS:
        if tp[k] + fp[k] + fn[k] == 0:
            continue
        prec = tp[k] / (tp[k] + fp[k]) if tp[k] + fp[k] else None
        rec = tp[k] / (tp[k] + fn[k]) if tp[k] + fn[k] else None
        table[k] = {"tp": tp[k], "fp": fp[k], "fn": fn[k],
                    "precision": round(prec, 3) if prec is not None else None,
                    "recall": round(rec, 3) if rec is not None else None}
    T, F, N = sum(tp.values()), sum(fp.values()), sum(fn.values())
    table["ALL"] = {"tp": T, "fp": F, "fn": N,
                    "precision": round(T / (T + F), 3) if T + F else None,
                    "recall": round(T / (T + N), 3) if T + N else None}
    return table, errors


def run(parsers) -> dict:
    results: dict = defaultdict(dict)
    for parser in parsers:
        for set_name, names in SETS.items():
            preds, labels = {}, {}
            for name in names:
                recs, lab = _load(name)
                lab = {f"{name}:{k}": v for k, v in lab.items()}
                if hasattr(parser, "parse_many"):
                    got = parser.parse_many(recs)
                    preds.update({f"{name}:{k}": v for k, v in got.items()})
                else:
                    preds.update({f"{name}:{r['record_id']}": parser.parse(r) for r in recs if r["type"] == "frame"})
                labels.update(lab)
            table, errors = score(preds, labels)
            results[parser.name][set_name] = {"by_kind": table, "errors": errors[:40], "n_errors": len(errors)}
    return results


def main() -> None:
    parsers = [RuleParser()]
    if "--llm" in sys.argv:
        llm = LLMParser()
        if llm.available():
            parsers.append(llm)
        else:
            print("GEMINI_API_KEY not set: skipping the LLM parser")
    results = run(parsers)
    (DATA / "eval").mkdir(exist_ok=True)
    (DATA / "eval" / "perception_results.json").write_text(json.dumps(results, indent=1))
    for pname, sets in results.items():
        print(f"\n=== {pname} parser ===")
        print(f"{'set':<20}{'precision':>10}{'recall':>8}{'TP':>6}{'FP':>5}{'FN':>5}{'frames wrong':>14}")
        for s, r in sets.items():
            a = r["by_kind"]["ALL"]
            print(f"{s:<20}{a['precision']:>10}{a['recall']:>8}{a['tp']:>6}{a['fp']:>5}{a['fn']:>5}{r['n_errors']:>14}")


if __name__ == "__main__":
    main()
