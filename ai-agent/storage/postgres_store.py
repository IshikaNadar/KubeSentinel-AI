"""PostgreSQL persistence for KubeSentinel AI incidents and remediation audit logs."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import settings

logger = logging.getLogger("kubesentinel.storage")


class IncidentStore:
    """Persists incidents and audit trail in PostgreSQL, with safe in-memory fallback for unit tests."""

    def __init__(self) -> None:
        self.pg_enabled = False
        self._memory_incidents: List[Dict[str, Any]] = []
        self._memory_audits: List[Dict[str, Any]] = []
        self._init_schema()

    def _connect(self):
        import psycopg2

        return psycopg2.connect(
            host=settings.postgres_host,
            port=settings.postgres_port,
            dbname=settings.postgres_db,
            user=settings.postgres_user,
            password=settings.postgres_password,
            connect_timeout=3,
        )

    def _init_schema(self) -> None:
        if not settings.postgres_password:
            logger.info("POSTGRES_PASSWORD unset; using in-memory store")
            return
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS sre_incidents (
                            id VARCHAR(32) PRIMARY KEY,
                            alert_name VARCHAR(128) NOT NULL,
                            severity VARCHAR(32) NOT NULL,
                            namespace VARCHAR(64) NOT NULL,
                            workload VARCHAR(128) NOT NULL,
                            status VARCHAR(32) NOT NULL,
                            diagnosis_source VARCHAR(64) NOT NULL,
                            diagnosis_source_detail TEXT,
                            root_cause TEXT NOT NULL,
                            confidence DOUBLE PRECISION,
                            evidence_json TEXT NOT NULL,
                            proposed_action VARCHAR(64) NOT NULL,
                            remediation_rationale TEXT,
                            remediation_params_json TEXT NOT NULL,
                            verification_result TEXT,
                            mttd_seconds DOUBLE PRECISION,
                            mttr_seconds DOUBLE PRECISION,
                            created_at TIMESTAMPTZ NOT NULL,
                            resolved_at TIMESTAMPTZ
                        );
                        CREATE TABLE IF NOT EXISTS sre_audit_logs (
                            id SERIAL PRIMARY KEY,
                            timestamp TIMESTAMPTZ NOT NULL,
                            incident_id VARCHAR(32) NOT NULL,
                            action VARCHAR(128) NOT NULL,
                            actor VARCHAR(128) NOT NULL,
                            outcome VARCHAR(64) NOT NULL,
                            details TEXT
                        );
                        """
                    )
                conn.commit()
            self.pg_enabled = True
            logger.info("PostgreSQL SRE incident & audit store initialized")
        except Exception as exc:
            self.pg_enabled = False
            logger.warning("PostgreSQL store unavailable (%s); falling back to in-memory storage", exc)

    def clear_memory(self) -> None:
        self._memory_incidents.clear()
        self._memory_audits.clear()

    def save_incident(self, inc: Dict[str, Any]) -> None:
        if not self.pg_enabled:
            self._memory_incidents.insert(0, inc)
            return
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO sre_incidents (
                            id, alert_name, severity, namespace, workload, status,
                            diagnosis_source, diagnosis_source_detail, root_cause, confidence,
                            evidence_json, proposed_action, remediation_rationale,
                            remediation_params_json, verification_result, mttd_seconds,
                            mttr_seconds, created_at, resolved_at
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (id) DO UPDATE SET
                            status = EXCLUDED.status,
                            verification_result = EXCLUDED.verification_result,
                            mttr_seconds = EXCLUDED.mttr_seconds,
                            resolved_at = EXCLUDED.resolved_at;
                        """,
                        (
                            inc["id"],
                            inc["alert_name"],
                            inc["severity"],
                            inc["namespace"],
                            inc["workload"],
                            inc["status"],
                            inc.get("diagnosis_source", "unknown"),
                            inc.get("diagnosis_source_detail", ""),
                            inc["root_cause"],
                            inc.get("confidence"),
                            json.dumps(inc.get("evidence", [])),
                            inc["proposed_action"],
                            inc.get("remediation_rationale", ""),
                            json.dumps(inc.get("remediation_params", {})),
                            inc.get("verification_result"),
                            inc.get("mttd_seconds"),
                            inc.get("mttr_seconds"),
                            inc["created_at"],
                            inc.get("resolved_at"),
                        ),
                    )
                conn.commit()
        except Exception as exc:
            logger.error("Failed persisting incident to PostgreSQL: %s", exc)
            self._memory_incidents.insert(0, inc)

    def get_incident(self, incident_id: str) -> Optional[Dict[str, Any]]:
        for inc in self.list_incidents(limit=100):
            if inc["id"] == incident_id:
                return inc
        return None

    def update_incident(self, inc: Dict[str, Any]) -> None:
        if not self.pg_enabled:
            for idx, existing in enumerate(self._memory_incidents):
                if existing["id"] == inc["id"]:
                    self._memory_incidents[idx] = inc
                    return
            self._memory_incidents.insert(0, inc)
            return
        self.save_incident(inc)

    def list_incidents(self, limit: int = 50) -> List[Dict[str, Any]]:
        if not self.pg_enabled:
            return list(self._memory_incidents[:limit])
        try:
            from psycopg2.extras import RealDictCursor

            with self._connect() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute("SELECT * FROM sre_incidents ORDER BY created_at DESC LIMIT %s", (limit,))
                    rows = cur.fetchall()
            result = []
            for r in rows:
                result.append({
                    "id": r["id"],
                    "alert_name": r["alert_name"],
                    "severity": r["severity"],
                    "namespace": r["namespace"],
                    "workload": r["workload"],
                    "status": r["status"],
                    "diagnosis_source": r["diagnosis_source"],
                    "diagnosis_source_detail": r["diagnosis_source_detail"],
                    "root_cause": r["root_cause"],
                    "confidence": r["confidence"],
                    "evidence": json.loads(r["evidence_json"]),
                    "proposed_action": r["proposed_action"],
                    "remediation_rationale": r["remediation_rationale"],
                    "remediation_params": json.loads(r["remediation_params_json"]),
                    "verification_result": r["verification_result"],
                    "mttd_seconds": r["mttd_seconds"],
                    "mttr_seconds": r["mttr_seconds"],
                    "created_at": r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"]),
                    "resolved_at": r["resolved_at"].isoformat() if r["resolved_at"] and hasattr(r["resolved_at"], "isoformat") else r["resolved_at"],
                })
            return result
        except Exception as exc:
            logger.error("Failed reading incidents from PostgreSQL: %s", exc)
            return list(self._memory_incidents[:limit])

    def record_audit(self, incident_id: str, action: str, actor: str, outcome: str, details: str = "") -> None:
        now = datetime.now(timezone.utc)
        entry = {
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "incident_id": incident_id,
            "action": action,
            "actor": actor,
            "outcome": outcome,
            "details": details,
        }
        if not self.pg_enabled:
            self._memory_audits.insert(0, entry)
            return
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO sre_audit_logs (timestamp, incident_id, action, actor, outcome, details)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (now, incident_id, action, actor, outcome, details),
                    )
                conn.commit()
        except Exception as exc:
            logger.error("Failed persisting audit entry to PostgreSQL: %s", exc)
            self._memory_audits.insert(0, entry)

    def list_audit_logs(self, limit: int = 100) -> List[Dict[str, Any]]:
        if not self.pg_enabled:
            return list(self._memory_audits[:limit])
        try:
            from psycopg2.extras import RealDictCursor

            with self._connect() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute("SELECT * FROM sre_audit_logs ORDER BY id DESC LIMIT %s", (limit,))
                    rows = cur.fetchall()
            return [
                {
                    "timestamp": r["timestamp"].strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "incident_id": r["incident_id"],
                    "action": r["action"],
                    "actor": r["actor"],
                    "outcome": r["outcome"],
                    "details": r["details"] or "",
                }
                for r in rows
            ]
        except Exception as exc:
            logger.error("Failed reading audit logs from PostgreSQL: %s", exc)
            return list(self._memory_audits[:limit])


incident_store = IncidentStore()
