#!/usr/bin/env python3
"""
Incident Memory Store - ZEROHUM-CHAOS v2
SQLite-based persistent memory for incidents, decisions, and outcomes.
The LLM references this to make informed decisions based on past experience.
"""

import sqlite3
import json
import logging
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from pathlib import Path

logger = logging.getLogger(__name__)

DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT UNIQUE NOT NULL,
    timestamp TEXT NOT NULL,
    container TEXT NOT NULL,
    failure_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    metrics_snapshot TEXT,
    container_logs TEXT,
    dependency_state TEXT,
    decision TEXT,
    action_taken TEXT,
    outcome TEXT,
    recovery_duration_seconds REAL,
    explanation TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    reasoning TEXT,
    action TEXT NOT NULL,
    confidence REAL,
    llm_response TEXT,
    executed BOOLEAN DEFAULT 0,
    FOREIGN KEY (incident_id) REFERENCES incidents(incident_id)
);

CREATE TABLE IF NOT EXISTS outcomes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    success BOOLEAN NOT NULL,
    duration_seconds REAL,
    final_status TEXT,
    metrics_after TEXT,
    lessons_learned TEXT,
    FOREIGN KEY (incident_id) REFERENCES incidents(incident_id)
);

CREATE TABLE IF NOT EXISTS anomaly_baselines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    container TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    baseline_mean REAL,
    baseline_std REAL,
    sample_count INTEGER,
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_incidents_container ON incidents(container);
CREATE INDEX IF NOT EXISTS idx_incidents_timestamp ON incidents(timestamp);
CREATE INDEX IF NOT EXISTS idx_incidents_failure_type ON incidents(failure_type);
CREATE INDEX IF NOT EXISTS idx_outcomes_success ON outcomes(success);
"""


class IncidentStore:
    """
    Persistent memory store for incident history.
    Enables the LLM to learn from past incidents and make better decisions.
    """

    def __init__(self, db_path: str = '/app/data/incidents.db'):
        self.db_path = db_path
        self._local = threading.local()
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        logger.info(f"Incident Store initialized at {db_path}")

    def _get_conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, 'conn') or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
        return self._local.conn

    def _init_db(self):
        conn = self._get_conn()
        conn.executescript(DB_SCHEMA)
        conn.commit()

    def record_incident(self, incident: Dict) -> str:
        conn = self._get_conn()
        incident_id = incident.get('incident_id',
            f"inc-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{incident.get('container', 'unknown')}")

        conn.execute("""
            INSERT OR REPLACE INTO incidents
            (incident_id, timestamp, container, failure_type, severity,
             metrics_snapshot, container_logs, dependency_state,
             decision, action_taken, outcome, recovery_duration_seconds, explanation)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            incident_id,
            incident.get('timestamp', datetime.utcnow().isoformat()),
            incident.get('container', 'unknown'),
            incident.get('failure_type', 'unknown'),
            incident.get('severity', 'unknown'),
            json.dumps(incident.get('metrics_snapshot', {})),
            incident.get('container_logs', ''),
            json.dumps(incident.get('dependency_state', {})),
            json.dumps(incident.get('decision', {})),
            incident.get('action_taken', ''),
            incident.get('outcome', ''),
            incident.get('recovery_duration_seconds', 0),
            incident.get('explanation', '')
        ))
        conn.commit()
        logger.info(f"Incident recorded: {incident_id}")
        return incident_id

    def record_decision(self, incident_id: str, decision: Dict):
        conn = self._get_conn()
        conn.execute("""
            INSERT INTO decisions (incident_id, timestamp, reasoning, action, confidence, llm_response, executed)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            incident_id,
            decision.get('timestamp', datetime.utcnow().isoformat()),
            decision.get('reasoning', ''),
            decision.get('action', 'none'),
            decision.get('confidence', 0.0),
            json.dumps(decision.get('llm_response', {})),
            decision.get('executed', False)
        ))
        conn.commit()

    def record_outcome(self, incident_id: str, outcome: Dict):
        conn = self._get_conn()
        conn.execute("""
            INSERT INTO outcomes (incident_id, timestamp, success, duration_seconds, final_status, metrics_after, lessons_learned)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            incident_id,
            outcome.get('timestamp', datetime.utcnow().isoformat()),
            outcome.get('success', False),
            outcome.get('duration_seconds', 0),
            outcome.get('final_status', 'unknown'),
            json.dumps(outcome.get('metrics_after', {})),
            outcome.get('lessons_learned', '')
        ))
        conn.commit()

    def get_similar_incidents(self, container: str, failure_type: str,
                              limit: int = 5) -> List[Dict]:
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT i.*, o.success as outcome_success, o.duration_seconds as outcome_duration,
                   o.lessons_learned
            FROM incidents i
            LEFT JOIN outcomes o ON i.incident_id = o.incident_id
            WHERE i.container = ? OR i.failure_type = ?
            ORDER BY i.timestamp DESC
            LIMIT ?
        """, (container, failure_type, limit)).fetchall()

        return [dict(row) for row in rows]

    def get_successful_recoveries(self, failure_type: str, limit: int = 10) -> List[Dict]:
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT i.*, o.success, o.duration_seconds
            FROM incidents i
            JOIN outcomes o ON i.incident_id = o.incident_id
            WHERE i.failure_type = ? AND o.success = 1
            ORDER BY o.duration_seconds ASC
            LIMIT ?
        """, (failure_type, limit)).fetchall()

        return [dict(row) for row in rows]

    def get_failure_patterns(self, container: str, hours: int = 24) -> Dict:
        conn = self._get_conn()
        since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()

        rows = conn.execute("""
            SELECT failure_type, COUNT(*) as count,
                   AVG(recovery_duration_seconds) as avg_recovery_time
            FROM incidents
            WHERE container = ? AND timestamp > ?
            GROUP BY failure_type
            ORDER BY count DESC
        """, (container, since)).fetchall()

        return {
            'container': container,
            'period_hours': hours,
            'patterns': [dict(row) for row in rows],
            'total_incidents': sum(r['count'] for r in rows)
        }

    def get_incident_timeline(self, limit: int = 50) -> List[Dict]:
        conn = self._get_conn()
        rows = conn.execute("""
            SELECT i.*, o.success as outcome_success, o.final_status
            FROM incidents i
            LEFT JOIN outcomes o ON i.incident_id = o.incident_id
            ORDER BY i.timestamp DESC
            LIMIT ?
        """, (limit,)).fetchall()

        return [dict(row) for row in rows]

    def update_anomaly_baseline(self, container: str, metric_name: str,
                                 mean: float, std: float, sample_count: int):
        conn = self._get_conn()
        conn.execute("""
            INSERT OR REPLACE INTO anomaly_baselines (container, metric_name, baseline_mean, baseline_std, sample_count, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (container, metric_name, mean, std, sample_count, datetime.utcnow().isoformat()))
        conn.commit()

    def get_anomaly_baseline(self, container: str, metric_name: str) -> Optional[Dict]:
        conn = self._get_conn()
        row = conn.execute("""
            SELECT * FROM anomaly_baselines
            WHERE container = ? AND metric_name = ?
            ORDER BY updated_at DESC LIMIT 1
        """, (container, metric_name)).fetchone()

        return dict(row) if row else None

    def get_stats(self) -> Dict:
        conn = self._get_conn()
        total = conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
        resolved = conn.execute("""
            SELECT COUNT(*) FROM outcomes WHERE success = 1
        """).fetchone()[0]

        return {
            'total_incidents': total,
            'resolved_incidents': resolved,
            'resolution_rate': resolved / total if total > 0 else 0
        }

    def close(self):
        if hasattr(self._local, 'conn') and self._local.conn:
            self._local.conn.close()
            self._local.conn = None
