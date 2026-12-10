"""Drone simulator: turns a scenario (who is where, when) into the stream the agent sees.

What it produces, in time order:
  * "frame" records while the drone is flying: telemetry + a text description of what
    the camera sees over one zone (this stands in for a real video frame).
  * "telemetry" heartbeat records every 5 minutes while the drone is docked: no video.

How the drone behaves (a simplified docked-drone autonomy loop):
  * PATROL: visit one zone per minute in a fixed order, so each zone is seen every ~7 min.
  * TRACK:  at night, if a frame shows a person, hold over that person and follow them,
            one frame every 30 s, until they leave. Without this, a 3-minute loiter
            could fall between two patrol visits and never be seen.
  * RTD:    if battery drops below 25%, return to dock immediately.
  * DOCKED: fly 90 min, then charge 25 min. After an emergency return, charge 45 min.

Everything is seeded, so the same scenario always produces the same stream.
"""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PROPERTY = yaml.safe_load((ROOT / "config" / "property.yaml").read_text())
ZONES: dict = PROPERTY["zones"]
PATROL_ORDER: list[str] = list(ZONES.keys())

NIGHT_START, NIGHT_END = dt.time(22, 0), dt.time(5, 0)
LOW_BATTERY_PCT = 25.0


def is_night(t: dt.datetime) -> bool:
    return t.time() >= NIGHT_START or t.time() < NIGHT_END


def hm(day: dt.date, s: str) -> dt.datetime:
    """'14:20' or '14:20:30' on a given day -> datetime."""
    parts = [int(p) for p in s.split(":")]
    while len(parts) < 3:
        parts.append(0)
    return dt.datetime.combine(day, dt.time(*parts))


@dataclass
class Segment:
    start: dt.datetime
    end: dt.datetime
    zone: str
    action: str


@dataclass
class Actor:
    """Something the camera can see: a person, vehicle, animal, object or condition."""

    id: str
    kind: str            # person | car | truck | van | bike | animal | package | bag | condition
    text: str            # how a frame describes it, e.g. "blue Ford F150 pickup"
    segments: list[Segment] = field(default_factory=list)
    variants: list[str] = field(default_factory=list)  # alternative wordings (held-out day)

    def where(self, t: dt.datetime) -> Segment | None:
        for seg in self.segments:
            if seg.start <= t < seg.end:
                return seg
        return None


@dataclass
class Scenario:
    name: str
    day: dt.date
    actors: list[Actor]
    first_launch: str = "00:01"
    # Extra battery drain: list of (start, end, percent per minute) e.g. a windy spell.
    wind: list[tuple[str, str, float]] = field(default_factory=list)
    # Telemetry dropouts: list of (start, end); frames inside lose GPS/altitude/battery.
    telemetry_dropouts: list[tuple[str, str]] = field(default_factory=list)
    messy_wording: bool = False   # held-out day: varied wording, synonyms and negations
    seed: int = 0


EMPTY_TUNED = "{label}: clear, no activity"
EMPTY_MESSY = [
    "{label}: clear, no activity",
    "{label}: no vehicles or people present",
    "{label} empty, nobody around",
    "nothing moving at the {label}",
    "{label}: no person visible, area quiet",
    "{label} looks normal, no movement detected",
]


def _describe(zone: str, present: list[tuple[Actor, Segment]], rng: random.Random, messy: bool) -> str:
    label = ZONES[zone]["label"]
    if not present:
        template = rng.choice(EMPTY_MESSY) if messy else EMPTY_TUNED
        return template.format(label=label)
    parts = []
    for actor, seg in present:
        name = rng.choice(actor.variants) if (messy and actor.variants) else actor.text
        parts.append(f"{name} {seg.action}".strip())
    return f"{label}: " + "; ".join(parts)


def simulate(scn: Scenario, with_truth: bool = False) -> list[dict]:
    """Run the drone through the scenario's day and return the record stream.

    with_truth=True adds a hidden "_truth" field to each frame listing the actors really
    in view. The agent never sees it; it is only used to score the perception step.
    """
    rng = random.Random(scn.seed)
    patrol = PROPERTY["patrol"]
    day_start = dt.datetime.combine(scn.day, dt.time(0, 0))
    day_end = day_start + dt.timedelta(days=1)

    wind = [(hm(scn.day, a), hm(scn.day, b), rate) for a, b, rate in scn.wind]
    dropouts = [(hm(scn.day, a), hm(scn.day, b)) for a, b in scn.telemetry_dropouts]

    records: list[dict] = []
    frame_no = 0
    tele_no = 0

    t = hm(scn.day, scn.first_launch)
    if t > day_start:  # the drone was docked before its first launch
        state, dock_end = "DOCKED", t
        t = day_start
    else:
        state, dock_end = "FLIGHT", None
    flight_start = t
    battery = 100.0
    patrol_idx = 0
    tracking: Actor | None = None
    next_heartbeat = t

    while t < day_end:
        if state == "DOCKED":
            if t >= dock_end:
                state, flight_start, battery, patrol_idx = "FLIGHT", t, 100.0, 0
                continue
            if t >= next_heartbeat:
                tele_no += 1
                records.append({
                    "record_id": f"T{tele_no:04d}", "type": "telemetry", "day": scn.day.isoformat(),
                    "ts": t.isoformat(timespec="seconds"), "mode": "DOCKED", "zone": None,
                    "lat": PROPERTY["dock"]["lat"], "lon": PROPERTY["dock"]["lon"], "alt_m": 0.0,
                    "battery_pct": round(min(100.0, battery), 1), "description": None,
                })
                next_heartbeat = t + dt.timedelta(minutes=5)
            t += dt.timedelta(minutes=1)
            battery = min(100.0, battery + 3.0)
            continue

        # ---- flying: decide where the camera points ----
        if tracking is not None:
            seg = tracking.where(t)
            if seg is None:              # subject has left the property: resume patrol
                tracking = None
        if tracking is not None:
            zone, mode = tracking.where(t).zone, "TRACK"
        else:
            zone, mode = PATROL_ORDER[patrol_idx % len(PATROL_ORDER)], "PATROL"
            patrol_idx += 1

        present = [(a, a.where(t)) for a in scn.actors if a.where(t) and a.where(t).zone == zone]

        # Night-time person seen while patrolling -> start tracking them from this frame.
        if tracking is None and is_night(t):
            people = [a for a, _ in present if a.kind == "person"]
            if people:
                tracking, mode = people[0], "TRACK"

        step = dt.timedelta(seconds=patrol["track_frame_seconds"]) if tracking else dt.timedelta(minutes=1)
        rate = patrol["battery_drain_per_min"] + sum(r for a, b, r in wind if a <= t < b)
        low_battery = battery < LOW_BATTERY_PCT
        if low_battery:
            mode = "RTD"

        z = ZONES[zone]
        frame_no += 1
        rec = {
            "record_id": f"F{frame_no:04d}", "type": "frame", "day": scn.day.isoformat(),
            "ts": t.isoformat(timespec="seconds"), "mode": mode, "zone": zone,
            "lat": z["lat"], "lon": z["lon"], "alt_m": float(z["alt_m"]),
            "battery_pct": round(battery, 1),
            "description": _describe(zone, present, rng, scn.messy_wording),
        }
        if any(a <= t < b for a, b in dropouts):
            rec.update({"lat": None, "lon": None, "alt_m": None, "battery_pct": None})
        if with_truth:
            rec["_truth"] = [{"actor": a.id, "kind": a.kind, "text": a.text} for a, _ in present]
        records.append(rec)

        battery -= rate * step.total_seconds() / 60
        t += step

        if low_battery:                       # emergency return: long charge
            state, dock_end, tracking = "DOCKED", t + dt.timedelta(minutes=45), None
            next_heartbeat = t
        elif tracking is None and t - flight_start >= dt.timedelta(minutes=patrol["flight_minutes"]):
            state, dock_end = "DOCKED", t + dt.timedelta(minutes=patrol["dock_minutes"])
            next_heartbeat = t

    return records
