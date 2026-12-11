"""Unit tests for policy enforcement, ActionIntent digest, SQLite WAL, and JSON-LD export."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from the_missing_piece.engine import (
    acquire_evidence,
    assess_contract,
    build_demo_contract,
    compute_payload_sha256,
    emit_answer,
)
from the_missing_piece.models import TruthState
from the_missing_piece.policy import (
    ActionIntent,
    PolicyConfig,
    PolicyViolationError,
    authorize_acquisition,
    resolve_safe_path,
)
from the_missing_piece.storage import EpistemicStore, export_jsonld


class TestPolicyAndStorage(unittest.TestCase):
    def test_action_intent_digest_and_tamper_detection(self) -> None:
        digest = compute_payload_sha256("sample")
        intent = ActionIntent.create("c1", "n1", TruthState.SATISFIED, digest)
        self.assertTrue(intent.verify())
        tampered = ActionIntent(
            contract_id=intent.contract_id,
            node_id="other_node",
            outcome=intent.outcome,
            payload_sha256=intent.payload_sha256,
            channel=intent.channel,
            estimated_cost=intent.estimated_cost,
            dry_run=intent.dry_run,
            intent_digest=intent.intent_digest,
        )
        self.assertFalse(tampered.verify())
        with self.assertRaises(PolicyViolationError):
            authorize_acquisition(tampered, PolicyConfig(read_only=False), allow_write=True)

    def test_read_only_blocks_write_but_allows_dry_run(self) -> None:
        digest = compute_payload_sha256("sample")
        ro = PolicyConfig(read_only=True)
        write_intent = ActionIntent.create("c1", "n1", TruthState.SATISFIED, digest, dry_run=False)
        with self.assertRaises(PolicyViolationError):
            authorize_acquisition(write_intent, ro, allow_write=False)

        dry_intent = ActionIntent.create("c1", "n1", TruthState.SATISFIED, digest, dry_run=True)
        authorize_acquisition(dry_intent, ro, allow_write=False)

    def test_path_containment_blocks_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            safe = resolve_safe_path(base, "sub/dossier.html")
            self.assertTrue(str(safe).startswith(str(base.resolve())))
            with self.assertRaises(PolicyViolationError):
                resolve_safe_path(base, "../../etc/passwd")

    def test_sqlite_wal_store_and_jsonld_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "epistemic.db"
            store = EpistemicStore(db_path)
            contract = build_demo_contract()
            store.save_contract(contract)
            loaded = store.load_contract(contract.contract_id)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.claim, contract.claim)

            receipt, _ = acquire_evidence(
                contract,
                [],
                node_id="data_parity",
                outcome=TruthState.SATISFIED,
                source="manifest.json",
                summary="Matched split.",
            )
            self.assertTrue(store.save_receipt(contract.contract_id, receipt))
            self.assertFalse(store.save_receipt(contract.contract_id, receipt))

            ok, detail = store.integrity_check()
            self.assertTrue(ok)
            self.assertIn("wal", detail.lower())

            receipts = store.load_receipts(contract.contract_id)
            assessment = assess_contract(contract, receipts)
            answer = emit_answer(contract, receipts)
            jld = export_jsonld(contract, assessment, receipts, answer)
            self.assertIn("@context", jld)
            self.assertIn("@graph", jld)
            self.assertGreaterEqual(len(jld["@graph"]), 3)


if __name__ == "__main__":
    unittest.main()
