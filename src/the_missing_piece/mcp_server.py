"""Stdio MCP JSON-RPC 2.0 server for The Missing Piece."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .engine import (
    acquire_evidence,
    assess_contract,
    build_demo_contract,
    compute_payload_sha256,
    emit_answer,
)
from .models import TruthState
from .policy import ActionIntent, PolicyConfig, authorize_acquisition
from .storage import EpistemicStore


TOOLS: list[dict[str, Any]] = [
    {
        "name": "assess_contract",
        "description": "Evaluate an AnswerContract under Kleene 3-valued logic and return status, gaps, and EVSI-ranked questions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "contract_id": {"type": "string", "description": "Contract ID (defaults to demo fixture)."}
            },
        },
    },
    {
        "name": "find_gaps",
        "description": "Compute minimal hitting-set Gap Map over unresolved AND/OR prerequisite branches.",
        "inputSchema": {
            "type": "object",
            "properties": {"contract_id": {"type": "string"}},
        },
    },
    {
        "name": "rank_acquisitions",
        "description": "Score permitted acquisition actions by EVSI / cost with interval bounds.",
        "inputSchema": {
            "type": "object",
            "properties": {"contract_id": {"type": "string"}},
        },
    },
    {
        "name": "acquire_evidence",
        "description": "Ingest a SHA-256 deduplicated evidence receipt for a prerequisite node.",
        "inputSchema": {
            "type": "object",
            "required": ["node_id", "outcome", "source", "summary"],
            "properties": {
                "contract_id": {"type": "string"},
                "node_id": {"type": "string"},
                "outcome": {"type": "string", "enum": ["SATISFIED", "VIOLATED", "UNKNOWN"]},
                "source": {"type": "string"},
                "summary": {"type": "string"},
                "dry_run": {"type": "boolean"},
            },
        },
    },
    {
        "name": "emit_answer",
        "description": "Emit a verified or conditionally parameterized answer (or abstain if hard gaps remain).",
        "inputSchema": {
            "type": "object",
            "properties": {"contract_id": {"type": "string"}},
        },
    },
    {
        "name": "verify_state",
        "description": "Verify SQLite WAL integrity and policy configuration.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


class MissingMCPServer:
    """Line-delimited JSON-RPC 2.0 MCP server."""

    def __init__(self, db_path: Path) -> None:
        self.store = EpistemicStore(db_path)
        self.policy = PolicyConfig(read_only=False)

    def _get_contract_and_receipts(self, contract_id: str | None):
        cid = contract_id or "demo-ml-model-compare-v1"
        contract = self.store.load_contract(cid)
        if contract is None:
            contract = build_demo_contract()
            if cid == contract.contract_id:
                self.store.save_contract(contract)
        receipts = self.store.load_receipts(contract.contract_id)
        return contract, receipts

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        method = req.get("method", "")
        req_id = req.get("id")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "the-missing-piece", "version": __version__},
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            try:
                payload = self._dispatch_tool(name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                        "isError": False,
                    },
                }
            except Exception as exc:  # noqa: BLE001
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }

        if req_id is None:
            return None
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        cid = args.get("contract_id")
        if name == "verify_state":
            ok, detail = self.store.integrity_check()
            return {"ok": ok, "detail": detail, "contracts": self.store.list_contract_ids()}

        contract, receipts = self._get_contract_and_receipts(cid)
        if name == "assess_contract":
            return assess_contract(contract, receipts).to_dict()
        if name == "find_gaps":
            res = assess_contract(contract, receipts)
            return {
                "contract_id": contract.contract_id,
                "minimal_hitting_sets": [g.to_dict() for g in res.minimal_hitting_sets],
            }
        if name == "rank_acquisitions":
            res = assess_contract(contract, receipts)
            return {
                "contract_id": contract.contract_id,
                "ranked_questions": [q.to_dict() for q in res.ranked_questions],
            }
        if name == "acquire_evidence":
            outcome = TruthState(args["outcome"])
            dry_run = bool(args.get("dry_run", False))
            digest = compute_payload_sha256(
                f"{args['node_id']}|{outcome.value}|{args['source']}|{args['summary']}"
            )
            intent = ActionIntent.create(
                contract_id=contract.contract_id,
                node_id=args["node_id"],
                outcome=outcome,
                payload_sha256=digest,
                dry_run=dry_run,
            )
            authorize_acquisition(intent, self.policy, allow_write=not dry_run)
            receipt, is_dup = acquire_evidence(
                contract,
                receipts,
                node_id=args["node_id"],
                outcome=outcome,
                source=args["source"],
                summary=args["summary"],
            )
            if not dry_run:
                self.store.save_receipt(contract.contract_id, receipt)
            return {"receipt": receipt.to_dict(), "deduplicated": is_dup, "dry_run": dry_run}
        if name == "emit_answer":
            return emit_answer(contract, receipts).to_dict()

        raise ValueError(f"Unknown tool: {name}")


def serve_stdio(db_path: Path) -> int:
    """Run blocking stdio JSON-RPC loop."""
    server = MissingMCPServer(db_path)
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            req = json.loads(stripped)
        except json.JSONDecodeError as exc:
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = server.handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0
