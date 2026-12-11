"""Rule engine: turns detections and entity history into evidence-graded alerts.

Every alert ("incident") states:
  * observed:   the facts, each tied to a frame ID (what the drone actually saw)
  * inferred:   what the agent concludes from those facts
  * confidence: high / moderate / low, from how many frames agree (lowered for vague words
                or LLM-read frames)
  * action:     what the operator should do

One incident per entity (de-duplication by entity, item D): further rule hits on the same
person or vehicle within 10 minutes are merged into the open incident and can raise its
level. So a loiterer produces ONE alert that grows ("at the gate at night" -> "loitering"
-> "now at the fence"), not ten copies.

Known entities are checked per VISIT (item C): a known entity is downgraded to an info log
only inside its expected window, on an allowed day, in an allowed zone, and while its dwell
is within the limit. Anything else is treated as unknown, with a note saying why.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import yaml

from .baseline import Baseline
from .simulator import ROOT, ZONES
from .tracker import Entity, TrackEvent, Visit

CFG = yaml.safe_load((ROOT / "config" / "rules.yaml").read_text())
KNOWN = yaml.safe_load((ROOT / "config" / "known_entities.yaml").read_text())["known_entities"]
LEVELS = ["Info", "Medium", "High", "Critical"]
VEHICLES = {"car", "truck", "van", "bike"}


def _t(ts: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ts)


def _hm(ts: str) -> str:
    return ts[11:16]


def _clock(s: str) -> dt.time:
    h, m = s.split(":")
    return dt.time(int(h), int(m))


def _in_window(t: dt.time, window: str) -> bool:
    a, b = (_clock(x) for x in window.split("-"))
    return a <= t <= b if a <= b else (t >= a or t <= b)


def is_night(ts: str) -> bool:
    n = CFG["night"]
    return _in_window(_t(ts).time(), f"{n['start']}-{n['end']}")


def is_working_hours(ts: str) -> bool:
    w = CFG["working_hours"]
    return _in_window(_t(ts).time(), f"{w['start']}-{w['end']}")


def zlabel(zone: str | None) -> str:
    return ZONES[zone]["label"] if zone in ZONES else "site"


@dataclass
class Incident:
    id: str
    key: str
    level: str
    title: str
    zone: str | None
    first_ts: str
    last_ts: str
    entity_id: str | None = None
    entity_label: str | None = None
    rules: list[str] = field(default_factory=list)
    observed: list[dict] = field(default_factory=list)   # {ts, record_id, text}
    inferred: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    confidence: str = "low"
    weak_evidence: bool = False      # vague wording or LLM-read frames involved
    title_rule: str = ""

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in (
            "id", "level", "title", "zone", "first_ts", "last_ts", "entity_id", "entity_label",
            "rules", "observed", "inferred", "notes", "actions", "confidence")}


class RuleEngine:
    @property
    def alerts(self) -> list[Incident]:
        """Incidents that need a human: Medium and above. Info-level ones are context."""
        return [i for i in self.incidents if i.level != "Info"]

    def context_items(self) -> list[Incident]:
        return [i for i in self.incidents if i.level == "Info"]

    def __init__(self, baseline: Baseline | None = None):
        self.cfg = CFG
        self.baseline = baseline
        self.incidents: list[Incident] = []
        self.info: list[dict] = []
        self._open: dict[str, Incident] = {}
        self._fired: set[tuple] = set()          # (rule, entity/visit key) already fired
        self._known_logged: set[tuple] = set()
        self._telemetry_streak: list[dict] = []
        self._zone_last_seen: dict[str, str] = {}
        self._coverage_alerted = False
        self._person_last_in_zone: dict[str, str] = {}

    # ------------------------------------------------------------------ helpers
    def _note_info(self, ts: str, text: str, record_id: str, kind: str = "info") -> None:
        self.info.append({"ts": ts, "time": _hm(ts), "text": text, "record_id": record_id, "kind": kind})

    def known_status(self, ent: Entity, visit: Visit, ts: str, zone: str | None) -> tuple[str, dict | None, str]:
        """Return (status, known entry, reason). status: valid | outside | not_known."""
        attrs = {"colour": ent.colour, "make": ent.make, "model": ent.model, "descriptor": ent.descriptor}
        for k in KNOWN:
            if k["type"] != ent.kind:
                continue
            if any(attrs.get(f) != v for f, v in k["match"].items()):
                continue
            t = _t(ts)
            reasons = []
            if t.strftime("%a") not in k["days"]:
                reasons.append(f"not expected on {t.strftime('%a')}")
            if not any(_in_window(t.time(), w) for w in k["windows"]):
                reasons.append(f"outside its window ({', '.join(k['windows'])})")
            if k.get("zones") and zone not in k["zones"]:
                reasons.append(f"not on its usual route ({zlabel(zone)})")
            if k.get("max_dwell_min") is not None and visit.duration_min() > k["max_dwell_min"]:
                reasons.append(f"on site {round(visit.duration_min())} min, more than its usual {k['max_dwell_min']}")
            if reasons:
                return "outside", k, "; ".join(reasons)
            return "valid", k, "in its expected window and behaving as usual"
        return "not_known", None, ""

    def _confidence(self, inc: Incident) -> str:
        if inc.key.startswith("system:"):
            return "high"          # direct telemetry measurement, not an interpretation
        n = len({o["record_id"] for o in inc.observed})
        c = self.cfg["confidence"]
        level = "high" if n >= c["high_frames"] else "moderate" if n >= c["moderate_frames"] else "low"
        if inc.weak_evidence:
            level = {"high": "moderate", "moderate": "low", "low": "low"}[level]
        return level

    def _hit(self, key: str, rule: str, level: str, title: str, ts: str, zone: str | None,
             record_id: str, observed_text: str, inferred: str, ent: Entity | None = None,
             note: str | None = None, weak: bool = False) -> Incident:
        inc = self._open.get(key)
        window = dt.timedelta(minutes=self.cfg["dedupe"]["window_min"])
        if inc is None or _t(ts) - _t(inc.last_ts) > window:
            inc = Incident(id=f"A{len(self.incidents) + 1:02d}", key=key, level=level, title=title,
                           zone=zone, first_ts=ts, last_ts=ts, title_rule=rule,
                           entity_id=ent.id if ent else None, entity_label=ent.label if ent else None)
            self.incidents.append(inc)
            self._open[key] = inc
        if rule not in inc.rules:
            inc.rules.append(rule)
            inc.inferred.append(inferred)
            action = self.cfg["actions"][rule]
            if action not in inc.actions:
                inc.actions.append(action)
        elif rule in ("R2", "R5"):          # keep the latest dwell / unattended time
            inc.inferred[inc.rules.index(rule)] = inferred
        if LEVELS.index(level) > LEVELS.index(inc.level) or (
                level == inc.level and inc.title_rule == "R8" and rule != "R8"):
            inc.level, inc.title, inc.title_rule = level, title, rule
        if note:
            prefix = note.split(" but ")[0]
            inc.notes = [n for n in inc.notes if not n.startswith(prefix)] + [note]
        if record_id and record_id not in {o["record_id"] for o in inc.observed}:
            inc.observed.append({"ts": ts, "record_id": record_id, "text": observed_text})
        inc.last_ts = ts
        inc.weak_evidence = inc.weak_evidence or weak
        inc.confidence = self._confidence(inc)
        return inc

    def _add_evidence(self, key: str, ts: str, record_id: str, text: str) -> None:
        """A further frame of an open incident: more evidence, higher confidence."""
        inc = self._open.get(key)
        window = dt.timedelta(minutes=self.cfg["dedupe"]["window_min"])
        if inc and _t(ts) - _t(inc.last_ts) <= window and record_id not in {o["record_id"] for o in inc.observed}:
            inc.observed.append({"ts": ts, "record_id": record_id, "text": text})
            inc.last_ts = ts
            inc.confidence = self._confidence(inc)

    # ------------------------------------------------------------------ main entry
    def process(self, rec: dict, events: list[TrackEvent]) -> None:
        ts, rid = rec["ts"], rec["record_id"]
        desc = rec.get("description") or ""
        obs = f"{_hm(ts)} {zlabel(rec.get('zone'))}: {desc.split(':', 1)[-1].strip()}" if desc else ""

        self._drone_rules(rec)
        if rec.get("type") == "frame":
            self._zone_last_seen[rec["zone"]] = ts
        self._coverage_rule(rec)

        for ev in events:
            if ev.type == "visit_end" or ev.entity is None:
                continue
            ent, v, zone = ev.entity, ev.visit, ev.zone
            weak = bool(ev.detection and (ev.detection.confidence < 1 or ev.detection.parser == "llm"))
            if ent.kind == "person":
                self._person_last_in_zone[zone] = ts
                self._person_rules(ev, ent, v, zone, ts, rid, obs, weak)
            elif ent.kind in VEHICLES:
                self._vehicle_rules(ev, ent, v, zone, ts, rid, obs)
            elif ent.kind in ("package", "bag"):
                self._object_rules(ev, ent, v, zone, ts, rid, obs)
            elif ent.kind == "condition":
                self._hazard_rules(ev, ent, v, zone, ts, rid, obs)
            if ev.type == "visit_start":
                self._baseline_rule(ev, ent, v, zone, ts, rid, obs, weak)

    # ------------------------------------------------------------------ rules by subject
    def _person_rules(self, ev, ent, v, zone, ts, rid, obs, weak) -> None:
        key = f"entity:{ent.id}:v{v.number}"
        status, known, reason = self.known_status(ent, v, ts, zone)
        night = is_night(ts)
        restricted = zone in self.cfg["restricted_zones"] and not is_working_hours(ts)

        if status == "valid" and (night or restricted):
            if (ent.id, v.number) not in self._known_logged:
                self._known_logged.add((ent.id, v.number))
                self._note_info(ts, f"Known: {known['name']} at {zlabel(zone)}, {_hm(ts)} ({reason}). "
                                    f"Logged, not alerted.", rid, "known")
            return

        note = (f"Matches the description of '{known['name']}' but {reason}, so it is NOT treated as known."
                if status == "outside" else None)
        fired_before = key in self._open
        if night:
            self._hit(key, "R1", self.cfg["rules"]["R1_night_person"]["level"],
                      f"Person at {zlabel(zone)} at night, {_hm(v.start)}", ts, zone, rid, obs,
                      f"Unidentified {ent.label} on site at night", ent, note, weak)
        r2 = self.cfg["rules"]["R2_loitering"]
        dwell = v.dwell_min(ts)
        if dwell >= r2["min_dwell_min"] and (night or zone in r2["day_zones"]):
            self._hit(key, "R2", r2["level_night"] if night else r2["level_day"],
                      f"Person loitering at {zlabel(v.zones[0])}, {_hm(v.start)}", ts, zone, rid, obs,
                      f"{ent.label[0].upper() + ent.label[1:]} has stayed {round(dwell, 1)} min at {zlabel(zone)}",
                      ent, note, weak)
        if restricted:
            self._hit(key, "R4", self.cfg["rules"]["R4_restricted_after_hours"]["level"],
                      f"Person in restricted {zlabel(zone)} after hours, {_hm(ts)}", ts, zone, rid, obs,
                      f"Unauthorised presence in a restricted zone ({zlabel(zone)}) outside working hours",
                      ent, note, weak)
        if fired_before:
            self._add_evidence(key, ts, rid, obs)

    def _vehicle_rules(self, ev, ent, v, zone, ts, rid, obs) -> None:
        status, known, reason = self.known_status(ent, v, ts, zone)
        name = ent.label[0].upper() + ent.label[1:]
        if ev.type != "visit_start":
            self._add_evidence(f"entity:{ent.id}:repeat", ts, rid, obs)
            return
        if status == "valid":
            self._note_info(ts, f"Known vehicle: {known['name']} ({ent.label}) at {zlabel(zone)}, {_hm(ts)}, "
                                f"visit {v.number} today.", rid, "known")
            return
        r3 = self.cfg["rules"]["R3_repeat_vehicle"]
        if v.number >= r3["min_visits"]:
            prev = ent.visits[v.number - 2]
            note = (f"Matches '{known['name']}' but {reason}." if status == "outside" else None)
            first = ent.visits[0]
            inc0 = self._open.get(f"entity:{ent.id}:repeat")
            if inc0 is None or _t(ts) - _t(inc0.last_ts) > dt.timedelta(minutes=self.cfg["dedupe"]["window_min"]):
                self._open.pop(f"entity:{ent.id}:repeat", None)
            self._hit(f"entity:{ent.id}:repeat", "R3", r3["level_unknown"],
                      f"{name} back for visit {v.number} today, {_hm(ts)}", ts, zone, rid, obs,
                      f"Unknown vehicle returning (first seen {_hm(ent.visits[0].start)}, last left about "
                      f"{_hm(prev.last_seen)}): unlogged visitor or someone surveying the site", ent, note)
            inc = self._open[f"entity:{ent.id}:repeat"]
            if first.frames and first.frames[0] not in {o["record_id"] for o in inc.observed}:
                inc.observed.insert(0, {"ts": first.start, "record_id": first.frames[0],
                                        "text": f"{_hm(first.start)} first visit: {ent.label} at "
                                                f"{zlabel(first.zones[0])}"})
                inc.confidence = self._confidence(inc)
        else:
            self._note_info(ts, f"Unknown vehicle: {ent.label} at {zlabel(zone)}, {_hm(ts)} (first visit today).",
                            rid, "vehicle")
            r10 = self.cfg["rules"].get("R10_night_vehicle")
            if r10 and is_night(ts):        # by day a first-time vehicle is usually a delivery; at night it needs a look
                note = (f"Matches '{known['name']}' but {reason}." if status == "outside" else None)
                self._hit(f"entity:{ent.id}:night", "R10", r10["level"],
                          f"Unknown vehicle at night: {ent.label} at {zlabel(zone)}, {_hm(ts)}", ts, zone, rid, obs,
                          f"Unregistered vehicle on site at night ({ent.label}), not seen earlier today", ent, note)

    def _object_rules(self, ev, ent, v, zone, ts, rid, obs) -> None:
        r5 = self.cfg["rules"]["R5_unattended_object"]
        minutes = (_t(ts) - _t(v.start)).total_seconds() / 60
        person_since = self._person_last_in_zone.get(zone)
        attended = person_since is not None and person_since > v.start
        key = f"entity:{ent.id}:v{v.number}"
        if minutes >= r5["min_minutes"] and not attended:
            self._hit(key, "R5", r5["level"], f"Unattended {ent.label} at {zlabel(zone)} since {_hm(v.start)}",
                      ts, zone, rid, obs, f"{ent.label[0].upper() + ent.label[1:]} left for {round(minutes)} min "
                      f"with no one near it", ent)
        elif key in self._open:
            self._add_evidence(key, ts, rid, obs)

    def _hazard_rules(self, ev, ent, v, zone, ts, rid, obs) -> None:
        r7 = self.cfg["rules"]["R7_hazard"]
        cond = ent.signature[1]
        key = f"entity:{ent.id}:v{v.number}"
        if cond in ("smoke", "fire"):
            self._hit(key, "R7", r7["level"], f"{cond.title()} at {zlabel(zone)}, {_hm(v.start)}", ts, zone, rid,
                      obs, f"Possible fire at {zlabel(zone)}", ent)
        elif cond == "gate_open":
            night = is_night(ts)
            self._hit(key, "R7", r7["level"] if night else r7["gate_open_day_level"],
                      f"Main gate left open{' at night' if night else ''}, {_hm(v.start)}", ts, zone, rid, obs,
                      "Perimeter breach risk: gate open with no vehicle passing", ent)

    def _baseline_rule(self, ev, ent, v, zone, ts, rid, obs, weak) -> None:
        if self.baseline is None:
            return
        r8 = self.cfg["rules"]["R8_unusual_vs_baseline"]
        status, _, _ = self.known_status(ent, v, ts, zone)
        if status == "valid":
            return
        n = self.baseline.count_near(zone, ent.kind, int(ts[11:13]), r8["hour_window"])
        if 0 <= n <= r8["max_normal_count"]:
            key = f"entity:{ent.id}:v{v.number}" if ent.kind not in VEHICLES else f"entity:{ent.id}:repeat"
            self._hit(key, "R8", r8["level"], f"Unusual: {ent.label} at {zlabel(zone)} around {ts[11:13]}:00",
                      ts, zone, rid, obs,
                      f"Never seen at {zlabel(zone)} within 2 h of this time on any of the "
                      f"{self.baseline.n_days} normal days", ent, None, weak)

    # ------------------------------------------------------------------ drone and coverage
    def _drone_rules(self, rec: dict) -> None:
        if rec.get("type") != "frame":
            return
        r6 = self.cfg["rules"]["R6_drone_safety"]
        ts, rid = rec["ts"], rec["record_id"]
        bat = rec.get("battery_pct")
        if bat is not None and bat < r6["low_battery_pct"] and ("battery", _hm(ts)[:2]) not in self._fired:
            self._fired.add(("battery", _hm(ts)[:2]))
            self._hit(f"system:battery:{ts[:13]}", "R6", r6["level"],
                      f"Drone battery low ({bat}%), returning to dock, {_hm(ts)}", ts, None, rid,
                      f"{_hm(ts)} telemetry: battery {bat}%, mode {rec.get('mode')}",
                      f"Battery under {r6['low_battery_pct']}%: the drone must return to dock and the site "
                      f"will be unwatched while it charges")
        lost = rec.get("battery_pct") is None or rec.get("lat") is None
        if lost:
            self._telemetry_streak.append(rec)
        else:
            self._telemetry_streak = []
        if len(self._telemetry_streak) == r6["telemetry_lost_frames"]:
            first = self._telemetry_streak[0]
            inc = None
            for r in self._telemetry_streak:
                inc = self._hit(f"system:telemetry:{first['ts']}", "R6", r6["level"],
                                f"Telemetry lost on {r6['telemetry_lost_frames']} frames in a row, {_hm(first['ts'])}",
                                r["ts"], None, r["record_id"],
                                f"{_hm(r['ts'])} telemetry: no GPS, altitude or battery reading",
                                "Drone position and battery unknown: possible link or sensor fault")
            inc.first_ts = first["ts"]

    def _coverage_rule(self, rec: dict) -> None:
        r9 = self.cfg["rules"]["R9_coverage_gap"]
        ts = rec["ts"]
        if len(self._zone_last_seen) < len(ZONES):
            return
        if r9["night_only"] and not is_night(ts):
            return
        oldest_zone, oldest = min(self._zone_last_seen.items(), key=lambda kv: kv[1])
        gap = (_t(ts) - _t(oldest)).total_seconds() / 60
        if gap >= r9["min_unobserved_min"]:
            if not self._coverage_alerted:
                self._coverage_alerted = True
                floor = r9.get("list_zones_unseen_min", 15)
                gaps = {z: (_t(ts) - _t(t)).total_seconds() / 60 for z, t in self._zone_last_seen.items()}
                unseen = [zlabel(z) for z, g in gaps.items() if g >= floor]
                shortest = min(g for g in gaps.values() if g >= floor)
                self._hit(f"system:coverage:{ts}", "R9", r9["level"],
                          f"Coverage gap: {len(unseen)} of {len(ZONES)} zones unwatched for {int(shortest)}+ min "
                          f"(longest {round(gap)} min), {_hm(ts)}",
                          ts, None, rec["record_id"],
                          f"{_hm(ts)} drone {rec.get('mode', '').lower() or 'status'}; zones not observed since "
                          f"{_hm(oldest)}: {', '.join(unseen)}",
                          f"The agent is blind: no frames from {', '.join(unseen)} for {round(gap)} min at night")
        else:
            self._coverage_alerted = False
