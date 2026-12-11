"""SQLite WAL event log and canonical JSON-LD export for AnswerContracts and receipts."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .models import (
    AnswerContract,
    AssessmentResult,
    ConditionalAnswer,
    EvidenceReceipt,
)

JSONLD_CONTEXT: dict[str, Any] = {
    "@vocab": "https://w3id.org/epistemic/the-missing-piece#",
    "schema": "https://schema.org/",
    "prov": "http://www.w3.org/ns/prov#",
    "contractId": "schema:identifier",
    "claim": "schema:claimReviewed",
    "status": "epistemicStatus",
    "receipts": "prov:wasDerivedFrom",
    "payloadSha256": "schema:sha256",
}


class EpistemicStore:
    """SQLite WAL-backed store for AnswerContracts, deduplicated receipts, and audit events."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.row_factory = sqlite3.Row
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS contracts (
                    contract_id TEXT PRIMARY KEY,
                    claim TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS receipts (
                    receipt_id TEXT PRIMARY KEY,
                    contract_id TEXT NOT NULL,
                    node_id TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_utc TEXT NOT NULL,
                    UNIQUE(contract_id, node_id, payload_sha256)
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    contract_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    created_utc TEXT NOT NULL
                );
                """
            )

    def save_contract(self, contract: AnswerContract) -> None:
        now = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(contract.to_dict(), sort_keys=True)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO contracts (contract_id, claim, domain, payload_json, updated_utc)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(contract_id) DO UPDATE SET
                    claim=excluded.claim,
                    domain=excluded.domain,
                    payload_json=excluded.payload_json,
                    updated_utc=excluded.updated_utc
                """,
                (contract.contract_id, contract.claim, contract.domain, payload, now),
            )
            conn.execute(
                "INSERT INTO events (contract_id, event_type, detail_json, created_utc) VALUES (?, ?, ?, ?)",
                (
                    contract.contract_id,
                    "CONTRACT_SAVED",
                    json.dumps({"nodes": len(contract.nodes), "actions": len(contract.actions)}),
                    now,
                ),
            )

    def load_contract(self, contract_id: str) -> AnswerContract | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM contracts WHERE contract_id = ?",
                (contract_id,),
            ).fetchone()
        if row is None:
            return None
        return AnswerContract.from_dict(json.loads(row["payload_json"]))

    def list_contract_ids(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT contract_id FROM contracts ORDER BY updated_utc DESC").fetchall()
        return [str(r["contract_id"]) for r in rows]

    def save_receipt(self, contract_id: str, receipt: EvidenceReceipt) -> bool:
        """Persist receipt; returns True if inserted, False if duplicate SHA-256."""
        now = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(receipt.to_dict(), sort_keys=True)
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO receipts
                (receipt_id, contract_id, node_id, payload_sha256, payload_json, created_utc)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    receipt.receipt_id,
                    contract_id,
                    receipt.node_id,
                    receipt.payload_sha256,
                    payload,
                    now,
                ),
            )
            inserted = cursor.rowcount > 0
            conn.execute(
                "INSERT INTO events (contract_id, event_type, detail_json, created_utc) VALUES (?, ?, ?, ?)",
                (
                    contract_id,
                    "RECEIPT_INGESTED" if inserted else "RECEIPT_DEDUPLICATED",
                    json.dumps({"receipt_id": receipt.receipt_id, "node_id": receipt.node_id}),
                    now,
                ),
            )
        return inserted

    def load_receipts(self, contract_id: str) -> list[EvidenceReceipt]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM receipts WHERE contract_id = ? ORDER BY rowid ASC",
                (contract_id,),
            ).fetchall()
        return [EvidenceReceipt.from_dict(json.loads(r["payload_json"])) for r in rows]

    def load_events(self, contract_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, event_type, detail_json, created_utc FROM events WHERE contract_id = ? ORDER BY id ASC",
                (contract_id,),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "event_type": r["event_type"],
                "detail": json.loads(r["detail_json"]),
                "created_utc": r["created_utc"],
            }
            for r in rows
        ]

    def integrity_check(self) -> tuple[bool, str]:
        with self._connect() as conn:
            row = conn.execute("PRAGMA integrity_check;").fetchone()
            wal = conn.execute("PRAGMA journal_mode;").fetchone()
        ok = row is not None and row[0] == "ok"
        mode = wal[0] if wal else "unknown"
        return ok, f"sqlite_integrity={row[0] if row else 'err'}, journal_mode={mode}"


def export_jsonld(
    contract: AnswerContract,
    assessment: AssessmentResult,
    receipts: list[EvidenceReceipt],
    answer: ConditionalAnswer | None = None,
) -> dict[str, Any]:
    """Build canonical JSON-LD document with @context and @graph."""
    graph: list[dict[str, Any]] = [
        {
            "@id": f"urn:contract:{contract.contract_id}",
            "@type": "AnswerContract",
            "contractId": contract.contract_id,
            "claim": contract.claim,
            "domain": contract.domain,
            "status": assessment.status.value,
            "rootTruth": assessment.root_truth.value,
            "decisionStakes": contract.decision_stakes,
            "minimalHittingSets": [g.to_dict() for g in assessment.minimal_hitting_sets],
            "rankedQuestions": [q.to_dict() for q in assessment.ranked_questions],
        }
    ]
    for nid, node in contract.nodes.items():
        graph.append(
            {
                "@id": f"urn:contract:{contract.contract_id}:node:{nid}",
                "@type": f"Prerequisite{node.kind.value}",
                "label": node.label,
                "truthState": assessment.node_truths[nid].value,
                "criticality": node.criticality.value,
            }
        )
    for r in receipts:
        graph.append(
            {
                "@id": f"urn:receipt:{r.receipt_id}",
                "@type": "prov:Entity",
                "nodeId": r.node_id,
                "outcome": r.outcome.value,
                "payloadSha256": r.payload_sha256,
                "source": r.source,
                "timestampUtc": r.timestamp_utc,
            }
        )
    if answer is not None:
        graph.append(
            {
                "@id": f"urn:contract:{contract.contract_id}:answer",
                "@type": "ConditionalAnswer",
                "status": answer.status.value,
                "abstained": answer.abstained,
                "answerText": answer.answer_text,
                "assumptions": answer.assumptions,
            }
        )
    return {"@context": JSONLD_CONTEXT, "@graph": graph}
