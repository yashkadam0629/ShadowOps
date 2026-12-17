"""Trace store: every shadow run and every case trace in SQLite, for replay and audit."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[1] / "results" / "shadowops.db"


class Store:
    def __init__(self, path: Path | str = DEFAULT):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS runs (run_id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, seed INTEGER, agent TEXT, n INTEGER, summary TEXT);
        CREATE TABLE IF NOT EXISTS records (run_id INTEGER, case_id TEXT, case_type TEXT, day INTEGER, subject TEXT,
            truth_action TEXT, rule_action TEXT, agent_action TEXT, executed_action TEXT, guard_ok INTEGER,
            guard_codes TEXT, corruption TEXT, record TEXT, PRIMARY KEY (run_id, case_id));
        """)

    def save_run(self, seed: int, agent: str, records, summary: dict) -> int:
        cur = self.db.execute("INSERT INTO runs (at, seed, agent, n, summary) VALUES (?,?,?,?,?)",
                              (time.strftime("%Y-%m-%dT%H:%M:%S"), seed, agent, len(records), json.dumps(summary)))
        rid = cur.lastrowid
        self.db.executemany("INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            (rid, r.case_id, r.case_type, r.day, r.subject, r.truth_action, r.rule_action, r.agent_action, r.executed_action,
             int(r.guard_ok), ",".join(r.guard_codes), r.corruption, json.dumps(r.to_dict(), default=str)) for r in records])
        self.db.commit()
        return rid

    def runs(self):
        return [dict(zip(["run_id", "at", "seed", "agent", "n", "summary"], r[:5] + (json.loads(r[5]),)))
                for r in self.db.execute("SELECT * FROM runs ORDER BY run_id DESC")]

    def record(self, run_id: int, case_id: str):
        r = self.db.execute("SELECT record FROM records WHERE run_id=? AND case_id=?", (run_id, case_id)).fetchone()
        return json.loads(r[0]) if r else None

    def list_records(self, run_id: int, filt: str = "all", limit: int = 300):
        where = {"all": "1", "disagree": "rule_action<>agent_action", "blocked": "guard_ok=0",
                 "agent_wrong": "agent_action<>truth_action", "faults": "truth_action NOT IN ('no_action','accept')"}[filt]
        cols = ["case_id", "case_type", "day", "subject", "truth_action", "rule_action", "agent_action", "executed_action", "guard_ok", "guard_codes", "corruption"]
        q = f"SELECT {','.join(cols)} FROM records WHERE run_id=? AND {where} ORDER BY day, case_id LIMIT ?"
        return [dict(zip(cols, r)) for r in self.db.execute(q, (run_id, limit))]
