"""The three kinds of simulated day, each with its ground truth.

1. INCIDENT DAY (Thu 10 Dec 2026): scripted to contain every case the brief and the
   Block 1 design ask for. The rules are developed against this day.
2. NORMAL DAYS (Thu 3 to Wed 9 Dec): routine activity only, with random variation.
   They train the "normal activity" baseline (rule R8) and measure false alarms.
3. HELD-OUT DAY (Fri 11 Dec): different wording, synonyms, negations and different
   incidents. Generated and frozen BEFORE the perception code was written, and never
   used to tune anything. It measures how the agent does on input it wasn't built for.

Ground truth lists what a correct agent should report. Tests compare against it, not
against whatever the code happens to output.
"""

from __future__ import annotations

import datetime as dt
import random

from .simulator import Actor, Scenario, Segment, hm

INCIDENT_DAY = dt.date(2026, 12, 10)
NORMAL_DAYS = [dt.date(2026, 12, 3) + dt.timedelta(days=i) for i in range(7)]
HELDOUT_DAY = dt.date(2026, 12, 11)


def _seg(day, start, end, zone, action):
    return Segment(hm(day, start), hm(day, end), zone, action)


def _vehicle_visit(day, arrive, depart, park_zone="parking"):
    """Enter through the main gate (2 min), park, leave through the gate (2 min)."""
    a, d = hm(day, arrive), hm(day, depart)
    two = dt.timedelta(minutes=2)
    return [
        Segment(a, a + two, "main_gate", "entering through the gate"),
        Segment(a + two, d - two, park_zone, "parked"),
        Segment(d - two, d, "main_gate", "leaving through the gate"),
    ]


# --------------------------------------------------------------------------------------
# 1. Incident day
# --------------------------------------------------------------------------------------

def incident_day() -> tuple[Scenario, dict]:
    d = INCIDENT_DAY
    actors = [
        Actor("loiterer", "person", "person in grey hoodie", [
            _seg(d, "00:01", "00:09", "main_gate", "standing near the gate, looking around"),
            _seg(d, "00:09", "00:13", "perimeter_fence", "walking along the fence"),
        ]),
        Actor("fake_guard", "person", "person in high-vis vest", [
            _seg(d, "01:05", "01:12", "perimeter_fence", "standing by the fence"),
        ]),
        Actor("guard_0300", "person", "person in high-vis vest", [
            _seg(d, "03:05", "03:08", "main_gate", "walking past the gate"),
            _seg(d, "03:08", "03:10", "driveway", "walking along the driveway"),
        ]),
        Actor("innova", "car", "white Toyota Innova",
              _vehicle_visit(d, "08:31", "18:34")),
        Actor("f150_visit1", "truck", "blue Ford F150 pickup",
              _vehicle_visit(d, "09:05", "09:40")),
        Actor("tata_ace", "van", "white Tata Ace van",
              _vehicle_visit(d, "10:40", "11:05", park_zone="garage")),
        Actor("backyard_person", "person", "person in blue shirt", [
            _seg(d, "12:30", "12:45", "backyard", "walking near the back wall"),
        ]),
        Actor("dog", "animal", "brown dog", [
            _seg(d, "13:15", "13:25", "backyard", "sniffing around"),
        ]),
        Actor("f150_visit2", "truck", "blue Ford F150 pickup",
              _vehicle_visit(d, "14:20", "14:50")),
        Actor("courier", "person", "courier in red jacket", [
            _seg(d, "16:08", "16:10", "front_door", "dropping a parcel"),
        ]),
        Actor("parcel", "package", "cardboard package", [
            _seg(d, "16:10", "16:35", "front_door", "left on the doorstep"),
        ]),
        Actor("staff_pickup", "person", "person in white shirt", [
            _seg(d, "16:35", "16:37", "front_door", "picking up the parcel"),
        ]),
        Actor("gate_open", "condition", "main gate left open", [
            _seg(d, "22:30", "22:48", "main_gate", "with no vehicle in sight"),
        ]),
        Actor("guard_2300", "person", "person in high-vis vest", [
            _seg(d, "23:15", "23:18", "main_gate", "walking past the gate"),
            _seg(d, "23:18", "23:20", "driveway", "walking along the driveway"),
        ]),
    ]
    scn = Scenario(
        name="incident_day", day=d, actors=actors, seed=10,
        wind=[("02:30", "03:40", 0.5)],             # strong wind drains the battery early
        telemetry_dropouts=[("20:10", "20:13")],    # three frames lose GPS and battery
    )
    truth = {
        "day": d.isoformat(),
        "entity_facts": [
            {"entity": "blue Ford F150", "visits": 2, "first_seen": "09:06", "known": False},
            {"entity": "white Toyota Innova", "visits": 1, "known": True},
            {"entity": "white Tata Ace", "visits": 1, "known": True},
        ],
        "expected_alerts": [
            {"id": "A1", "rules": ["R1", "R2", "R4"], "level": "High", "zone": "main_gate",
             "window": ["00:01", "00:15"], "what": "Person in grey hoodie loitering at main gate from 00:01, then moves along the perimeter fence"},
            {"id": "A2", "rules": ["R1", "R4"], "level": "High", "zone": "perimeter_fence",
             "window": ["01:05", "01:15"], "what": "Person in high-vis vest at the fence outside the guard's patrol window: not downgraded"},
            {"id": "A3", "rules": ["R6"], "level": "High", "zone": None,
             "window": ["02:55", "03:40"], "what": "Battery below 25% in strong wind: return to dock"},
            {"id": "A4", "rules": ["R9"], "level": "Medium", "zone": None,
             "window": ["03:00", "04:30"], "what": "Every zone unobserved for over 30 min at night while the drone charges"},
            {"id": "A5", "rules": ["R8"], "level": "Medium", "zone": "backyard",
             "window": ["12:30", "12:45"], "what": "Person in the backyard at midday: almost never seen on normal days"},
            {"id": "A6", "rules": ["R3"], "level": "Medium", "zone": "parking",
             "window": ["14:20", "14:30"], "what": "Unknown blue Ford F150 back for a second visit (first seen 09:06; gate entry missed, first seen at parking 14:25)"},
            {"id": "A7", "rules": ["R5"], "level": "Medium", "zone": "front_door",
             "window": ["16:20", "16:37"], "what": "Package left at the front door for over 10 min with no one near"},
            {"id": "A8", "rules": ["R6"], "level": "High", "zone": None,
             "window": ["20:10", "20:15"], "what": "Telemetry lost on 3 consecutive frames"},
            {"id": "A9", "rules": ["R7"], "level": "Critical", "zone": "main_gate",
             "window": ["22:30", "22:50"], "what": "Main gate left open at night"},
        ],
        "expected_info_not_alert": [
            {"what": "Night guard at 03:06 and 23:16: known, in window, short dwell", "rule": "R1 downgraded"},
            {"what": "White Toyota Innova arriving 08:31 and leaving 18:34", "rule": "known vehicle"},
            {"what": "White Tata Ace delivery 10:40 to 11:05", "rule": "known vehicle"},
            {"what": "Blue Ford F150 first entry 09:05", "rule": "unknown vehicle, single visit"},
            {"what": "Brown dog in backyard 13:15", "rule": "animal"},
        ],
    }
    return scn, truth


# --------------------------------------------------------------------------------------
# 2. Normal days
# --------------------------------------------------------------------------------------

STAFF = ["person in white shirt", "person in navy uniform", "person in green t-shirt",
         "person in black jacket", "person carrying a clipboard"]
VISITOR_CARS = [("car", "grey Maruti Swift"), ("car", "red Hyundai i20"), ("bike", "black Royal Enfield motorbike")]


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def normal_day(day: dt.date) -> Scenario:
    rng = random.Random(day.toordinal())
    weekday = day.strftime("%a")
    actors: list[Actor] = []

    def jitter(base: int, spread: int) -> int:
        return base + rng.randint(-spread, spread)

    # Night guard rounds at about 03:00 and 23:00: gate, then driveway.
    for base, tag in [(180, "0300"), (1380, "2300")]:
        s = jitter(base, 8)
        actors.append(Actor(f"guard_{tag}", "person", "person in high-vis vest", [
            _seg(day, _clock(s), _clock(s + 2), "main_gate", "walking past the gate"),
            _seg(day, _clock(s + 2), _clock(s + 4), "driveway", "walking along the driveway"),
        ]))
    # Site manager's car, Mon to Sat.
    if weekday != "Sun":
        actors.append(Actor("innova", "car", "white Toyota Innova",
                            _vehicle_visit(day, _clock(jitter(510, 12)), _clock(jitter(1110, 15)))))
    # Supply van on weekdays.
    if weekday not in ("Sat", "Sun"):
        a = jitter(630, 35)
        actors.append(Actor("tata_ace", "van", "white Tata Ace van",
                            _vehicle_visit(day, _clock(a), _clock(a + rng.randint(20, 35)), park_zone="garage")))
    # Staff moving around in working hours, never in the backyard or at the fence.
    for i in range(rng.randint(3, 6)):
        s = rng.randint(540, 1050)
        actors.append(Actor(f"staff{i}", "person", rng.choice(STAFF), [
            _seg(day, _clock(s), _clock(s + rng.randint(2, 8)),
                 rng.choice(["front_door", "garage", "parking", "driveway"]), "walking"),
        ]))
    # An occasional visitor vehicle, once at most.
    if rng.random() < 0.6:
        kind, text = rng.choice(VISITOR_CARS)
        a = rng.randint(600, 1020)
        actors.append(Actor("visitor", kind, text, _vehicle_visit(day, _clock(a), _clock(a + rng.randint(15, 40)))))
    # Courier drop, collected within a few minutes.
    if rng.random() < 0.5:
        s = rng.randint(660, 1020)
        actors += [
            Actor("courier", "person", "courier in red jacket",
                  [_seg(day, _clock(s), _clock(s + 2), "front_door", "dropping a parcel")]),
            Actor("parcel", "package", "cardboard package",
                  [_seg(day, _clock(s + 2), _clock(s + 2 + rng.randint(2, 6)), "front_door", "left on the doorstep")]),
        ]
    # The dog, some days.
    if rng.random() < 0.5:
        s = rng.randint(480, 1080)
        actors.append(Actor("dog", "animal", "brown dog",
                            [_seg(day, _clock(s), _clock(s + 8), "backyard", "sniffing around")]))

    return Scenario(name=f"normal_{day.isoformat()}", day=day, actors=actors, seed=day.toordinal())


# --------------------------------------------------------------------------------------
# 3. Held-out day: written and frozen before perception.py existed
# --------------------------------------------------------------------------------------

def heldout_day() -> tuple[Scenario, dict]:
    d = HELDOUT_DAY
    actors = [
        Actor("guard_0300", "person", "person in high-vis vest", [
            _seg(d, "03:04", "03:06", "main_gate", "passing the gate"),
            _seg(d, "03:06", "03:08", "driveway", "heading up the driveway"),
        ], variants=["guard in reflective high-vis vest", "person in high-vis vest"]),
        Actor("intruder", "person", "figure crouching", [
            _seg(d, "02:20", "02:27", "backyard", "near the back wall"),
        ], variants=["figure crouching", "someone crouched", "an individual hunched over"]),
        Actor("fake_guard", "person", "man wearing reflective vest", [
            _seg(d, "04:10", "04:18", "perimeter_fence", "standing still by the fence"),
        ], variants=["man wearing reflective vest", "man in a high-vis jacket"]),
        Actor("innova", "car", "white Toyota Innova", _vehicle_visit(d, "08:40", "18:20"),
              variants=["white Innova", "white Toyota Innova MPV"]),
        Actor("dzire_1", "car", "silver Maruti Dzire sedan", _vehicle_visit(d, "10:15", "10:45"),
              variants=["silver Dzire", "silver sedan (Maruti Dzire)"]),
        Actor("tata_ace", "van", "white Tata Ace", _vehicle_visit(d, "11:20", "11:50", park_zone="garage"),
              variants=["white Tata Ace mini truck", "small white Tata Ace"]),
        Actor("dzire_2", "car", "silver Maruti Dzire sedan", _vehicle_visit(d, "13:40", "14:05"),
              variants=["silver Dzire", "silver sedan (Maruti Dzire)"]),
        Actor("bolero", "truck", "black Mahindra Bolero pickup truck", _vehicle_visit(d, "15:00", "15:20"),
              variants=["black Bolero pickup truck", "black pickup truck (Mahindra Bolero)"]),
        Actor("courier", "person", "delivery man", [
            _seg(d, "15:30", "15:32", "front_door", "dropping a box"),
        ], variants=["delivery man", "man with a parcel"]),
        Actor("parcel", "package", "box", [
            _seg(d, "15:32", "15:40", "front_door", "on the doorstep"),
        ], variants=["box", "parcel"]),
        Actor("dzire_3", "car", "silver Maruti Dzire sedan", _vehicle_visit(d, "16:55", "17:10"),
              variants=["silver Dzire", "silver sedan (Maruti Dzire)"]),
        Actor("smoke", "condition", "smoke rising", [
            _seg(d, "19:20", "19:35", "garage", "from the garage roof"),
        ], variants=["smoke rising", "grey smoke coming out"]),
        Actor("guard_2300", "person", "person in high-vis vest", [
            _seg(d, "22:58", "23:01", "main_gate", "passing the gate"),
        ], variants=["guard in reflective high-vis vest"]),
    ]
    scn = Scenario(name="heldout_day", day=d, actors=actors, seed=11, messy_wording=True)
    truth = {
        "day": d.isoformat(),
        "entity_facts": [
            {"entity": "silver Maruti Dzire", "visits": 2, "first_seen": "10:20", "known": False,
             "note": "It visits 3 times; the 3rd visit (16:55) falls while the drone is docked, so only 2 are observable"},
        ],
        "unobservable": [
            "Black Mahindra Bolero pickup (15:00 to 15:20): never in frame",
            "Night guard rounds at 03:04 and 22:58: missed by patrol timing or docking",
            "Third Dzire visit at 16:55: drone docked",
        ],
        "expected_alerts": [
            {"id": "H1", "rules": ["R1", "R2", "R4"], "level": "High", "zone": "backyard",
             "window": ["02:20", "02:35"], "what": "Crouching figure loitering by the backyard wall at night"},
            {"id": "H2", "rules": ["R1", "R4"], "level": "High", "zone": "perimeter_fence",
             "window": ["04:10", "04:25"], "what": "Reflective vest at the fence outside the guard's window"},
            {"id": "H3", "rules": ["R3"], "level": "Medium", "zone": "main_gate",
             "window": ["13:40", "13:50"], "what": "Unknown silver Dzire enters a second time (first seen 10:20)"},
            {"id": "H4", "rules": ["R7"], "level": "Critical", "zone": "garage",
             "window": ["19:20", "19:40"], "what": "Smoke rising from the garage"},
        ],
        "expected_info_not_alert": [
            {"what": "Package on the doorstep 8 min: under the 10-min threshold", "rule": "R5 boundary"},
            {"what": "Empty frames worded as negations ('no person visible')", "rule": "must not detect a person"},
        ],
    }
    return scn, truth
