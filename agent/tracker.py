"""Entity tracker: the agent's memory of who and what it has seen today.

It answers three questions for every detection:
  1. Is this something I've seen before?            (matching)
  2. Is this a new visit, or the same one continuing? (visit counting)
  3. How long has it been in this zone?               (dwell time, for loitering)

Key design decision: a visit ends only when ABSENCE IS OBSERVED.
  The drone patrols and docks, so "not seen for 25 minutes" usually just means "the drone
  wasn't looking". If gaps alone ended visits, a car parked all day would be counted as a
  new entry after every charging break, a false "repeat vehicle" alarm (failure point 3 from
  the Block 1D architecture attack). So a visit closes only when the drone looks at the zone
  where the entity was last seen, and it isn't there any more (plus a short grace period for
  people, who move between zones).

Matching rules:
  * Vehicles: same kind + colour + make + model ("blue Ford F150").
  * People: same clothing descriptor ("grey hoodie", "high-vis"). People without one are
    matched only within the same zone.
  * Packages and bags: same kind in the same zone. Hazards: same condition in the same zone.

Known limitation (documented, not solved): two different people in the same clothing, or two
identical white vans, merge into one entity. Real re-identification needs image embeddings.
Because of this, the known-entity check is done per VISIT by the rules, not per entity: the
fake guard at 01:07 shares the real guard's entity but is judged on its own visit.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from .perception import Detection
from .simulator import ZONES

GRACE_MIN = {"person": 10, "animal": 10, "car": 5, "truck": 5, "van": 5, "bike": 5}


def _t(ts: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ts)


def _hm(ts: str) -> str:
    return ts[11:16]


def _zone_label(zone: str | None) -> str:
    return ZONES[zone]["label"] if zone in ZONES else (zone or "unknown zone")


def _norm_descriptor(desc: str | None) -> str | None:
    if not desc:
        return None
    low = desc.lower()
    if "high-vis" in low or "hi-vis" in low or "reflective" in low:
        return "high-vis"
    return low.strip()


def signature(det: Detection) -> tuple:
    if det.kind in ("car", "truck", "van", "bike"):
        return (det.kind, det.colour, det.make, det.model)
    if det.kind == "person":
        desc = _norm_descriptor(det.descriptor)
        return ("person", desc) if desc else ("person", None, det.zone)
    if det.kind == "condition":
        return ("condition", det.condition, det.zone)
    if det.kind in ("package", "bag"):
        return (det.kind, det.zone)
    return (det.kind, det.colour, det.label)


@dataclass
class Visit:
    number: int
    start: str
    last_seen: str
    zones: list[str] = field(default_factory=list)       # in order first seen
    zone_streak_start: str = ""                          # when it arrived in its current zone
    frames: list[str] = field(default_factory=list)      # evidence: record ids
    actions: list[str] = field(default_factory=list)
    absence_seen_at: str | None = None
    end: str | None = None

    @property
    def current_zone(self) -> str:
        return self.zones[-1]

    def dwell_min(self, now: str | None = None) -> float:
        """Minutes in the current zone so far (from first to last sighting there)."""
        end = now or self.last_seen
        return (_t(end) - _t(self.zone_streak_start)).total_seconds() / 60

    def duration_min(self) -> float:
        return (_t(self.end or self.last_seen) - _t(self.start)).total_seconds() / 60


@dataclass
class Entity:
    id: str
    kind: str
    label: str
    signature: tuple
    descriptor: str | None = None
    colour: str | None = None
    make: str | None = None
    model: str | None = None
    visits: list[Visit] = field(default_factory=list)

    @property
    def open_visit(self) -> Visit | None:
        return self.visits[-1] if self.visits and self.visits[-1].end is None else None

    @property
    def n_visits(self) -> int:
        return len(self.visits)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "kind": self.kind, "label": self.label, "descriptor": self.descriptor,
            "colour": self.colour, "make": self.make, "model": self.model, "visits": self.n_visits,
            "first_seen": self.visits[0].start if self.visits else None,
            "last_seen": self.visits[-1].last_seen if self.visits else None,
            "visit_log": [{"n": v.number, "start": v.start, "end": v.end, "last_seen": v.last_seen,
                           "zones": v.zones, "frames": v.frames} for v in self.visits],
        }


@dataclass
class TrackEvent:
    """Something the rules (and the log) should know about."""
    type: str          # visit_start | zone_change | seen | visit_end | uncertain
    ts: str
    record_id: str
    zone: str | None
    entity: Entity | None = None
    visit: Visit | None = None
    detection: Detection | None = None
    note: str = ""


class Tracker:
    def __init__(self) -> None:
        self.entities: dict[tuple, Entity] = {}
        self.log: list[dict] = []           # human-readable context lines

    def _entity_for(self, det: Detection) -> Entity:
        sig = signature(det)
        ent = self.entities.get(sig)
        if ent is None:
            desc = _norm_descriptor(det.descriptor)
            if det.kind != "person":
                label = det.label
            elif desc == "high-vis":
                label = "person in high-vis vest"
            elif desc and (desc.startswith("carrying") or desc == "crouching"):
                label = f"person {desc}"
            elif desc:
                label = f"person in {desc}"
            else:
                label = "person"
            ent = Entity(id=f"E{len(self.entities) + 1:02d}", kind=det.kind, label=label, signature=sig,
                         descriptor=_norm_descriptor(det.descriptor), colour=det.colour,
                         make=det.make, model=det.model)
            self.entities[sig] = ent
        return ent

    def _say(self, ts: str, text: str, entity: Entity | None, record_id: str, kind: str) -> None:
        self.log.append({"ts": ts, "time": _hm(ts), "text": text, "entity": entity.id if entity else None,
                         "record_id": record_id, "kind": kind})

    def update(self, rec: dict, detections: list[Detection]) -> list[TrackEvent]:
        """Feed one record (frame or docked heartbeat) with its detections."""
        events: list[TrackEvent] = []
        if rec.get("type") != "frame":
            return events
        ts, zone, rid = rec["ts"], rec.get("zone"), rec["record_id"]
        seen_now: set[str] = set()

        for det in detections:
            ent = self._entity_for(det)
            det.entity_id = ent.id
            seen_now.add(ent.id)
            v = ent.open_visit
            if v is None:
                v = Visit(number=ent.n_visits + 1, start=ts, last_seen=ts, zones=[zone], zone_streak_start=ts)
                ent.visits.append(v)
                prev = ent.visits[-2] if len(ent.visits) > 1 else None
                ctx = (f"visit {v.number} today, last seen {_hm(prev.last_seen)}" if prev
                       else "first sighting today")
                self._say(ts, f"{ent.label[0].upper() + ent.label[1:]} spotted at {_zone_label(zone)}, "
                              f"{_hm(ts)} ({ctx})", ent, rid, "visit_start")
                events.append(TrackEvent("visit_start", ts, rid, zone, ent, v, det))
            else:
                if zone != v.current_zone:
                    v.zones.append(zone)
                    v.zone_streak_start = ts
                    self._say(ts, f"{ent.label[0].upper() + ent.label[1:]} moved to {_zone_label(zone)}, {_hm(ts)}",
                              ent, rid, "zone_change")
                    events.append(TrackEvent("zone_change", ts, rid, zone, ent, v, det))
                else:
                    events.append(TrackEvent("seen", ts, rid, zone, ent, v, det))
                v.last_seen = ts
                v.absence_seen_at = None
            v.frames.append(rid)
            if det.action:
                v.actions.append(det.action)

        # Absence: the drone is looking at an entity's last zone and it isn't there.
        for ent in self.entities.values():
            v = ent.open_visit
            if v is None or ent.id in seen_now:
                continue
            if v.current_zone == zone and v.absence_seen_at is None:
                v.absence_seen_at = ts
            if v.absence_seen_at is not None:
                grace = GRACE_MIN.get(ent.kind, 0)
                if (_t(ts) - _t(v.last_seen)).total_seconds() / 60 >= grace:
                    v.end = v.last_seen
                    self._say(ts, f"{ent.label[0].upper() + ent.label[1:]} no longer seen "
                                  f"(last seen {_hm(v.last_seen)} at {_zone_label(v.current_zone)}, "
                                  f"on site about {round(v.duration_min())} min)", ent, rid, "visit_end")
                    events.append(TrackEvent("visit_end", ts, rid, v.current_zone, ent, v))
        return events

    def summary(self) -> list[dict]:
        return [e.to_dict() for e in self.entities.values()]
