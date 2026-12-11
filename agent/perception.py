"""Perception: turn a frame's text description into structured detections.

In a real system this step is an object detector or a vision-language model looking at
pixels. Here the "video frame" is a sentence, so perception means reading that sentence
reliably. Two parsers share one interface:

  RuleParser (default): keyword and pattern matching. Fast, free, deterministic and testable.
  LLMParser (optional): asks Gemini to return the same JSON. Used to compare accuracy.

Design rules (from the Block 1D architecture attack, items A):
  * Negations do not create detections: "no person visible" is not a person.
  * Synonyms map to one kind: man, woman, figure, someone, individual -> person;
    pickup, lorry -> truck; sedan, hatchback, MPV -> car; parcel, box -> package.
  * Known make/model beats the generic noun: "Tata Ace mini truck" is a van.
  * Vague words ("someone", "a figure") get lower confidence than explicit ones.
  * The zone comes from telemetry, not from the text, because messy text may not name it.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass

KINDS = ["person", "car", "truck", "van", "bike", "animal", "package", "bag", "condition"]


@dataclass
class Detection:
    record_id: str
    ts: str
    zone: str | None
    kind: str                     # one of KINDS
    label: str                    # short human label, e.g. "blue Ford F150"
    colour: str | None = None
    make: str | None = None
    model: str | None = None
    descriptor: str | None = None  # person clothing / features, e.g. "grey hoodie", "high-vis"
    action: str | None = None      # entering, leaving, parked, standing, walking, crouching ...
    condition: str | None = None   # for kind == condition: "smoke", "fire", "gate_open"
    confidence: float = 1.0
    source_text: str = ""
    parser: str = "rules"          # "rules" or "llm"
    entity_id: str | None = None   # filled in by the tracker

    def to_dict(self) -> dict:
        return asdict(self)


# ---- vocabulary ----------------------------------------------------------------------

COLOURS = ["white", "black", "grey", "gray", "silver", "blue", "red", "green", "yellow",
           "brown", "navy", "orange", "dark", "maroon"]

# (make, model) -> kind. Checked before generic nouns.
MAKE_MODEL = {
    ("ford", "f150"): "truck", ("toyota", "innova"): "car", ("tata", "ace"): "van",
    ("maruti", "dzire"): "car", ("maruti", "swift"): "car", ("hyundai", "i20"): "car",
    ("mahindra", "bolero"): "truck", ("royal", "enfield"): "bike",
}
MODEL_ONLY = {model: (make, kind) for (make, model), kind in MAKE_MODEL.items()}

NOUNS = {
    "person": ["person", "man", "woman", "figure", "someone", "individual", "guard", "courier",
               "intruder", "people", "boy", "girl", "worker", "visitor", "delivery man",
               "guy", "dude", "lady", "chap", "pedestrian", "stranger"],
    "truck": ["pickup", "truck", "lorry"],
    "van": ["van", "minivan"],
    "car": ["car", "sedan", "hatchback", "suv", "mpv", "jeep"],
    "bike": ["motorbike", "motorcycle", "bike", "scooter", "bicycle"],
    "animal": ["dog", "cat", "cow", "goat", "animal", "monkey"],
    "package": ["package", "parcel", "box", "carton"],
    "bag": ["bag", "backpack", "suitcase", "rucksack"],
}
VAGUE_PERSON = {"someone", "figure", "individual", "people"}

CONDITIONS = [
    ("fire", r"\b(fire|flames?|burning)\b"),
    ("smoke", r"\bsmoke\b"),
    ("gate_open", r"\bgate (is )?(left )?open\b"),
]

NEGATORS = {"no", "not", "nobody", "nothing", "without", "none", "never", "zero"}

# Zones where an "open" barrier means the gate itself.
GATE_ZONES = {"main_gate"}
_OPEN_BARRIER = r"\b(left (wide )?open|wide open|(is|stands?|standing) open|not closed|unlocked)\b"

# Words that describe an empty or quiet scene. A clause with no detection whose words are
# all in this list is understood ("all clear, nothing moving"). Any other leftover word means
# the rule parser did not understand the clause, and it is escalated to the LLM.
EMPTY_SCENE_WORDS = set("""
a an the and or of to in on at by is are was it its this that here there around about
all clear quiet calm normal nothing no nobody none zero empty vacant still dead silent
activity activities movement moving motion happening going sign signs report detected
visible present seen sight area scene looks look looking good fine ok okay one anyone
people person persons cars car vehicles vehicle anything everything completely totally
just right now currently so far yet same as usual observed
main gate driveway parking garage front door backyard perimeter fence back wall side roof
outside inside near entrance exit compound yard lot area
""".split())

ACTIONS = [
    ("entering", r"\b(entering|enters|arriving|coming in)\b"),
    ("leaving", r"\b(leaving|leaves|exiting|departing)\b"),
    ("parked", r"\bparked\b"),
    ("crouching", r"\b(crouch\w*|hunched|kneeling)\b"),
    ("loitering", r"\b(looking around|loitering|lingering|standing still)\b"),
    ("standing", r"\b(standing|waiting)\b"),
    ("walking", r"\b(walking|passing|heading|moving)\b"),
    ("dropping", r"\b(dropping|leaving a|dropped)\b"),
    ("picking_up", r"\bpicking up\b"),
    ("left_behind", r"\b(left on|on the doorstep|unattended)\b"),
]

_TOKEN = re.compile(r"[a-z0-9\-]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def _negated(tokens: list[str], i: int) -> bool:
    """True if a negator appears within the 3 tokens before position i."""
    return any(t in NEGATORS for t in tokens[max(0, i - 3):i])


def _find_noun(tokens: list[str]) -> tuple[str, str, int] | None:
    """First non-negated object noun in the clause: (kind, word, index)."""
    joined = " ".join(tokens)
    for i, tok in enumerate(tokens):
        if tok == "delivery" and i + 1 < len(tokens) and tokens[i + 1] == "man" and not _negated(tokens, i):
            return "person", "delivery man", i
        for kind, words in NOUNS.items():
            if tok in words and not _negated(tokens, i):
                return kind, tok, i
    del joined
    return None


def _descriptor(clause: str) -> str | None:
    low = clause.lower()
    if re.search(r"high-vis|hi-vis|reflective", low):
        return "high-vis"
    m = re.search(r"\b(?:in|wearing)\s+(?:a\s+)?([a-z\- ]+?)(?:\s+(?:standing|walking|near|by|at|with|carrying|dropping|picking|passing|heading|looking)\b|$|,|\()", low)
    if m:
        return m.group(1).strip()
    m = re.search(r"\bcarrying\s+(?:a\s+)?([a-z\-]+)", low)
    return f"carrying {m.group(1).strip()}" if m else None


def _action(clause: str) -> str | None:
    low = clause.lower()
    for name, pat in ACTIONS:
        if re.search(pat, low):
            return name
    return None


class RuleParser:
    name = "rules"

    def parse(self, rec: dict) -> list[Detection]:
        return self.explain(rec)[0]

    def explain(self, rec: dict) -> tuple[list[Detection], list[str]]:
        """Return (detections, clauses it could not understand)."""
        text = rec.get("description")
        if not text:
            return [], []
        body = text.split(":", 1)[1] if ":" in text else text
        out: list[Detection] = []
        unexplained: list[str] = []
        for clause in [c.strip() for c in body.split(";") if c.strip()]:
            # "White Innova and a silver Dzire parked": one clause, two objects.
            pieces = [p.strip() for p in re.split(r"\s+and\s+|,\s*|\s+&\s+", clause) if p.strip()]
            found = [d for d in (self._parse_clause(rec, p) for p in pieces) if d]
            if len(found) > 1:
                shared = next((d.action for d in reversed(found) if d.action), None)
                for d in found:
                    d.action = d.action or shared
            elif len(found) <= 1:
                whole = self._parse_clause(rec, clause)   # keep the full clause for context
                found = [whole] if whole else found
            if found:
                out.extend(found)
                if self._more_objects_than_found(clause, len(found)):
                    unexplained.append(clause)   # partly understood: let the LLM re-read it
            elif not self._understood_as_empty(clause):
                unexplained.append(clause)
        return out, unexplained

    @staticmethod
    def _more_objects_than_found(clause: str, n_found: int) -> bool:
        """Evidence of more objects than were detected: e.g. two colours or two known models
        ("white Innova n silver Dzire") but only one detection."""
        toks = _tokens(clause)
        colours = sum(1 for i, t in enumerate(toks) if t in COLOURS and not _negated(toks, i))
        models = sum(1 for i, t in enumerate(toks) if t in MODEL_ONLY and not _negated(toks, i))
        return max(colours, models) > n_found

    @staticmethod
    def _understood_as_empty(clause: str) -> bool:
        return all(t in EMPTY_SCENE_WORDS for t in _tokens(clause))

    def _parse_clause(self, rec: dict, clause: str) -> Detection | None:
        low = clause.lower()
        toks = _tokens(clause)
        base = dict(record_id=rec["record_id"], ts=rec["ts"], zone=rec.get("zone"), source_text=clause)

        # 1. Hazards and conditions first ("main gate left open with no vehicle in sight").
        for cond, pat in CONDITIONS:
            m = re.search(pat, low)
            if m and not _negated(toks, len(_tokens(low[:m.start()]))):
                return Detection(kind="condition", label=cond.replace("_", " "), condition=cond, **base)
        if rec.get("zone") in GATE_ZONES and re.search(_OPEN_BARRIER, low):
            return Detection(kind="condition", label="gate open", condition="gate_open", **base)

        colour = next((t if t != "gray" else "grey" for t in toks if t in COLOURS), None)

        # 2. Known make and model beat generic nouns ("Tata Ace mini truck" is a van).
        for i, tok in enumerate(toks):
            if tok in MODEL_ONLY and not _negated(toks, i):
                make, kind = MODEL_ONLY[tok]
                model = tok
                label = " ".join(x for x in [colour, make.title(), model.upper() if model in ("f150", "i20") else model.title()] if x)
                if make == "royal":
                    label = " ".join(x for x in [colour, "Royal Enfield"] if x)
                return Detection(kind=kind, label=label, colour=colour, make=make, model=model,
                                 action=_action(clause), **base)

        # 3. Generic nouns, skipping negated ones.
        found = _find_noun(toks)
        if not found:
            return None
        kind, word, _ = found
        if kind == "person":
            desc = _descriptor(clause)
            if re.search(r"crouch|hunched", low) and not desc:
                desc = "crouching"
            label = f"person ({desc})" if desc else "person"
            conf = 0.6 if word in VAGUE_PERSON else 1.0
            return Detection(kind="person", label=label, descriptor=desc, action=_action(clause),
                             confidence=conf, **base)
        label = " ".join(x for x in [colour, word] if x)
        return Detection(kind=kind, label=label, colour=colour, action=_action(clause), **base)


class LLMParser:
    """Same output as RuleParser, produced by Gemini. Optional: needs GEMINI_API_KEY.

    Frames are sent in batches to stay inside free-tier rate limits.
    """

    name = "llm"
    PROMPT = (
        "You read drone security camera frame descriptions and extract every object that is "
        "actually present. Ignore anything negated (e.g. 'no person visible'). Return ONLY a JSON "
        "list with one item per frame: {\"record_id\": str, \"detections\": [{\"kind\": one of "
        f"{KINDS}, \"colour\": str|null, \"make\": str|null, \"model\": str|null, "
        "\"descriptor\": str|null, \"action\": str|null, \"condition\": 'smoke'|'fire'|'gate_open'|null}]}.\n"
        "A Tata Ace is a van. A Ford F150 and a Mahindra Bolero are trucks. Each frame starts with "
        "the zone the drone is watching, in brackets: use it as context (e.g. 'left open' over the "
        "main gate means the gate is open). Text may be informal Indian English or Hinglish. Frames:\n"
    )

    def __init__(self, model: str | None = None, batch: int = 40, caller=None):
        self.model = model
        self.batch = batch
        self.caller = caller          # tests pass a fake; live calls use the hardened Gemini helper

    def available(self) -> bool:
        if self.caller is not None:
            return True
        from .llm_answer import _key  # imported here: llm_answer imports this module's neighbours
        return bool(_key())

    @staticmethod
    def _json_list(text: str) -> list:
        """Models sometimes wrap JSON in ```fences``` or add a sentence; take the outermost list."""
        text = text.strip()
        if text.startswith("```"):
            text = text.strip("`").split("\n", 1)[-1]
        start, end = text.find("["), text.rfind("]")
        if start < 0 or end < start:
            raise ValueError("Gemini reply held no JSON list")
        return json.loads(text[start:end + 1])

    def parse_many(self, recs: list[dict]) -> dict[str, list[Detection]]:
        if self.caller is not None:
            call = self.caller
        else:
            from .llm_answer import call_gemini   # retries, thinking settings, backup models
            call = call_gemini
        out: dict[str, list[Detection]] = {}
        frames = [r for r in recs if r.get("description")]
        for start in range(0, len(frames), self.batch):
            chunk = frames[start:start + self.batch]
            lines = "\n".join(f"{r['record_id']} [{(r.get('zone') or 'unknown').replace('_', ' ')}]: "
                              f"{r['description']}" for r in chunk)
            by_id = {r["record_id"]: r for r in chunk}
            for item in self._json_list(call(self.PROMPT + lines)):
                rec = by_id.get(item.get("record_id"))
                if not rec:
                    continue
                out[rec["record_id"]] = [
                    Detection(record_id=rec["record_id"], ts=rec["ts"], zone=rec.get("zone"),
                              kind=d.get("kind"),
                              label=" ".join(x for x in [d.get("colour"), d.get("make"), d.get("model") or d.get("kind")] if x),
                              colour=d.get("colour"), make=d.get("make"), model=d.get("model"),
                              descriptor=d.get("descriptor"), action=d.get("action"),
                              condition=d.get("condition"), source_text=rec["description"], confidence=0.8)
                    for d in item.get("detections", []) if d.get("kind") in KINDS   # unknown kinds are dropped
                ]
        return out


class HybridParser:
    """Rules first, LLM only where the rules are unsure.

    Every frame goes through the free, fast rule parser. A frame is escalated to the LLM
    only if one of its clauses was not understood: no object was found AND the leftover
    words are not a "nothing here" phrase. In tests on operator-style wording this is a small
    share of frames, so the LLM cost stays far inside the free tier.

    If the LLM is unavailable (no key, rate limit, network error), the rule result is kept
    and the frame is flagged as "uncertain" so the operator can see the agent didn't
    understand it, instead of it silently becoming "nothing happened".
    """

    name = "hybrid"

    def __init__(self, llm=None):
        self.rules = RuleParser()
        self.llm = llm if llm is not None else LLMParser()
        self.last_escalated: list[str] = []
        self.last_uncertain: dict[str, list[str]] = {}

    def parse_many(self, recs: list[dict]) -> dict[str, list[Detection]]:
        out: dict[str, list[Detection]] = {}
        to_llm: list[dict] = []
        unexplained: dict[str, list[str]] = {}
        for r in recs:
            if r.get("type", "frame") != "frame":
                continue
            dets, unk = self.rules.explain(r)
            out[r["record_id"]] = dets
            if unk:
                unexplained[r["record_id"]] = unk
                to_llm.append(r)
        self.last_escalated = [r["record_id"] for r in to_llm]
        self.last_uncertain = {}
        if to_llm and self.llm is not None and self.llm.available():
            try:
                got = self.llm.parse_many(to_llm)
                for rid, dets in got.items():
                    for d in dets:
                        d.parser = "llm"
                    out[rid] = dets
                missing = [r["record_id"] for r in to_llm if r["record_id"] not in got]
                self.last_uncertain = {rid: unexplained[rid] for rid in missing}
            except Exception as exc:  # rate limit, network, bad JSON: fail safe, never crash
                self.last_uncertain = dict(unexplained)
                self.llm_error = str(exc)
        else:
            self.last_uncertain = dict(unexplained)
        return out
