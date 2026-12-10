"""Frame-by-frame index: everything the agent saw and concluded, stored in one SQLite file.

Tables
  frames      every record: time, drone mode, zone, GPS, battery, frame text
  detections  every object found in a frame, linked to its frame and its entity
  entities    every tracked vehicle, person, object or hazard, with visit counts
  visits      each visit of each entity: start, end, zones, evidence frames
  alerts      evidence-graded incidents (Medium and above) and context items (Info)
  logs        the agent's running log: context lines, known-entity notes, uncertain frames
  frames_fts  full-text search over frame descriptions

Why SQLite for the prototype: no server, one file, standard SQL, and it deploys with the app.
At scale (100 drones, 1,000 sites) it would be replaced by a time-series/event store for
frames and telemetry, plus a vector database for image embeddings (see the report).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE frames (record_id TEXT, day TEXT, ts TEXT, type TEXT, mode TEXT, zone TEXT,
                     lat REAL, lon REAL, alt_m REAL, battery_pct REAL, description TEXT,
                     escalated INTEGER DEFAULT 0, uncertain INTEGER DEFAULT 0,
                     PRIMARY KEY (day, record_id));
CREATE TABLE detections (id INTEGER PRIMARY KEY, day TEXT, record_id TEXT, ts TEXT, zone TEXT,
                         kind TEXT, label TEXT, colour TEXT, make TEXT, model TEXT, descriptor TEXT,
                         action TEXT, condition TEXT, confidence REAL, parser TEXT, entity_id TEXT);
CREATE TABLE entities (day TEXT, entity_id TEXT, kind TEXT, label TEXT, descriptor TEXT, colour TEXT,
                       make TEXT, model TEXT, visits INTEGER, first_seen TEXT, last_seen TEXT,
                       PRIMARY KEY (day, entity_id));
CREATE TABLE visits (day TEXT, entity_id TEXT, n INTEGER, start TEXT, end_ts TEXT, last_seen TEXT,
                     zones TEXT, frames TEXT);
CREATE TABLE alerts (day TEXT, alert_id TEXT, level TEXT, title TEXT, zone TEXT, first_ts TEXT,
                     last_ts TEXT, entity_id TEXT, entity_label TEXT, rules TEXT, confidence TEXT,
                     observed TEXT, inferred TEXT, notes TEXT, actions TEXT);
CREATE TABLE logs (day TEXT, ts TEXT, kind TEXT, text TEXT, record_id TEXT, entity_id TEXT);
CREATE VIRTUAL TABLE frames_fts USING fts5(day UNINDEXED, record_id UNINDEXED, description);
CREATE INDEX idx_det ON detections(day, kind, ts);
CREATE INDEX idx_det_ent ON detections(day, entity_id);
CREATE INDEX idx_frames_ts ON frames(day, ts);
"""


def build(db_path: Path, days: dict[str, "DayResult"]) -> None:  # noqa: F821
    """Write the results of run_day() for each day into a fresh index file."""
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    for day, res in days.items():
        esc, unc = set(res.escalated), set(res.uncertain)
        con.executemany(
            "INSERT INTO frames VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(r["record_id"], day, r["ts"], r["type"], r.get("mode"), r.get("zone"), r.get("lat"), r.get("lon"),
              r.get("alt_m"), r.get("battery_pct"), r.get("description"),
              int(r["record_id"] in esc), int(r["record_id"] in unc)) for r in res.records])
        con.executemany("INSERT INTO frames_fts VALUES (?,?,?)",
                        [(day, r["record_id"], r["description"]) for r in res.records if r.get("description")])
        rows = []
        for rid, dets in res.detections.items():
            for d in dets:
                rows.append((day, rid, d.ts, d.zone, d.kind, d.label, d.colour, d.make, d.model, d.descriptor,
                             d.action, d.condition, d.confidence, d.parser, d.entity_id))
        con.executemany("INSERT INTO detections (day, record_id, ts, zone, kind, label, colour, make, model, "
                        "descriptor, action, condition, confidence, parser, entity_id) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        for e in res.tracker.entities.values():
            con.execute("INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (day, e.id, e.kind, e.label, e.descriptor, e.colour, e.make, e.model, e.n_visits,
                         e.visits[0].start if e.visits else None, e.visits[-1].last_seen if e.visits else None))
            for v in e.visits:
                con.execute("INSERT INTO visits VALUES (?,?,?,?,?,?,?,?)",
                            (day, e.id, v.number, v.start, v.end, v.last_seen, json.dumps(v.zones), json.dumps(v.frames)))
        for a in res.engine.incidents:
            con.execute("INSERT INTO alerts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (day, a.id, a.level, a.title, a.zone, a.first_ts, a.last_ts, a.entity_id, a.entity_label,
                         json.dumps(a.rules), a.confidence, json.dumps(a.observed), json.dumps(a.inferred),
                         json.dumps(a.notes), json.dumps(a.actions)))
        logs = [(day, x["ts"], x["kind"], x["text"], x["record_id"], x.get("entity")) for x in res.tracker.log]
        logs += [(day, x["ts"], x["kind"], x["text"], x["record_id"], None) for x in res.engine.info]
        con.executemany("INSERT INTO logs VALUES (?,?,?,?,?,?)", logs)
    con.commit()
    con.close()


class Index:
    """Read-side queries used by the dashboard and the question box."""

    def __init__(self, db_path: Path):
        self.con = sqlite3.connect(db_path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row

    def _q(self, sql: str, args=()) -> list[dict]:
        return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    # --- frames and detections -------------------------------------------------------------
    def days(self) -> list[str]:
        return [r["day"] for r in self._q("SELECT DISTINCT day FROM frames ORDER BY day")]

    def frames(self, day: str, start: str = "00:00", end: str = "23:59:59", zone: str | None = None,
               only_busy: bool = False) -> list[dict]:
        sql = ("SELECT * FROM frames WHERE day=? AND type='frame' AND substr(ts,12,8) BETWEEN ? AND ?")
        args: list = [day, _full(start), _full(end)]
        if zone:
            sql += " AND zone=?"
            args.append(zone)
        if only_busy:
            sql += " AND record_id IN (SELECT record_id FROM detections WHERE day=?)"
            args.append(day)
        return self._q(sql + " ORDER BY ts", args)

    def docks(self, day: str) -> list[dict]:
        """Charging periods: each DOCKED telemetry record up to the next camera frame.
        The camera records nothing while docked, so these are blind spots, not quiet periods."""
        rows = self._q("SELECT record_id, ts, type, mode, battery_pct, zone, description FROM frames "
                       "WHERE day=? ORDER BY ts", [day])
        out, cur = [], None
        for r in rows:
            if r["type"] == "telemetry" and r["mode"] == "DOCKED":
                if cur is None:
                    cur = {"record_id": r["record_id"], "start": r["ts"], "battery_start": r["battery_pct"]}
            elif r["type"] == "frame" and cur is not None:
                cur.update(end=r["ts"], next_frame=r["record_id"], next_zone=r["zone"],
                           next_description=r["description"], battery_end=r["battery_pct"])
                out.append(cur)
                cur = None
        if cur is not None:
            cur.update(end=None, next_frame="", next_zone="", next_description="", battery_end=None)
            out.append(cur)
        return out

    def detections(self, day: str, kind: str | list[str] | None = None, start: str = "00:00",
                   end: str = "23:59:59", zone: str | None = None, entity_id: str | None = None,
                   text: str | None = None) -> list[dict]:
        sql = ("SELECT d.*, f.description, f.mode FROM detections d JOIN frames f "
               "ON f.day=d.day AND f.record_id=d.record_id WHERE d.day=? AND substr(d.ts,12,8) BETWEEN ? AND ?")
        args: list = [day, _full(start), _full(end)]
        if kind:
            kinds = [kind] if isinstance(kind, str) else kind
            sql += f" AND d.kind IN ({','.join('?' * len(kinds))})"
            args += kinds
        if zone:
            sql += " AND d.zone=?"
            args.append(zone)
        if entity_id:
            sql += " AND d.entity_id=?"
            args.append(entity_id)
        if text:
            sql += " AND (lower(d.label) LIKE ? OR lower(f.description) LIKE ?)"
            args += [f"%{text.lower()}%", f"%{text.lower()}%"]
        return self._q(sql + " ORDER BY d.ts", args)

    def search(self, day: str, words: str) -> list[dict]:
        """Full-text search over frame descriptions (FTS5)."""
        q = " ".join(f'"{w}"' for w in words.split() if w.isalnum() or "-" in w)
        if not q:
            return []
        return self._q("SELECT f.* FROM frames_fts s JOIN frames f ON f.day=s.day AND f.record_id=s.record_id "
                       "WHERE s.day=? AND frames_fts MATCH ? ORDER BY f.ts", (day, q))

    # --- entities, alerts, logs ------------------------------------------------------------
    def entities(self, day: str, kind: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM entities WHERE day=?", [day]
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        return self._q(sql + " ORDER BY first_seen", args)

    def visits(self, day: str, entity_id: str) -> list[dict]:
        rows = self._q("SELECT * FROM visits WHERE day=? AND entity_id=? ORDER BY n", (day, entity_id))
        for r in rows:
            r["zones"], r["frames"] = json.loads(r["zones"]), json.loads(r["frames"])
        return rows

    def alerts(self, day: str, include_info: bool = False) -> list[dict]:
        sql = "SELECT * FROM alerts WHERE day=?" + ("" if include_info else " AND level != 'Info'")
        rows = self._q(sql + " ORDER BY first_ts", (day,))
        for r in rows:
            for k in ("rules", "observed", "inferred", "notes", "actions"):
                r[k] = json.loads(r[k])
        return rows

    def logs(self, day: str, kinds: list[str] | None = None) -> list[dict]:
        sql, args = "SELECT * FROM logs WHERE day=?", [day]
        if kinds:
            sql += f" AND kind IN ({','.join('?' * len(kinds))})"
            args += kinds
        return self._q(sql + " ORDER BY ts", args)

    def stats(self, day: str) -> dict:
        one = lambda sql: self.con.execute(sql, (day,)).fetchone()[0]
        levels = {r["level"]: r["n"] for r in self._q(
            "SELECT level, count(*) n FROM alerts WHERE day=? GROUP BY level", (day,))}
        return {
            "frames": one("SELECT count(*) FROM frames WHERE day=? AND type='frame'"),
            "frames_with_objects": one("SELECT count(DISTINCT record_id) FROM detections WHERE day=?"),
            "entities": one("SELECT count(*) FROM entities WHERE day=?"),
            "alerts": sum(v for k, v in levels.items() if k != "Info"),
            "levels": levels,
            "escalated": one("SELECT count(*) FROM frames WHERE day=? AND escalated=1"),
            "uncertain": one("SELECT count(*) FROM frames WHERE day=? AND uncertain=1"),
        }


def _full(hhmm: str) -> str:
    return hhmm if len(hhmm) == 8 else (hhmm + ":00" if len(hhmm) == 5 else hhmm)
