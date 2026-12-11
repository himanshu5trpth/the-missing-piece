"""Unit tests for Kleene 3-valued hypergraph, minimal hitting-set Gap Map, and EVSI/cost ranker."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from the_missing_piece.engine import (
    ContractValidationError,
    acquire_evidence,
    assess_contract,
    build_demo_contract,
    build_demo_split_receipt,
    compute_minimal_hitting_sets,
    emit_answer,
    evaluate_hypergraph,
    mutual_information_binary,
)
from the_missing_piece.models import (
    AnswerabilityStatus,
    AnswerContract,
    Criticality,
    NodeKind,
    PrerequisiteNode,
    TruthState,
)


class TestEngine(unittest.TestCase):
    def test_kleene_and_or_evaluation_and_demo_abstention(self) -> None:
        contract = build_demo_contract()
        assessment = assess_contract(contract)
        self.assertEqual(assessment.root_truth, TruthState.UNKNOWN)
        self.assertEqual(assessment.status, AnswerabilityStatus.ABSTAIN_MISSING_PREREQUISITES)
        self.assertIn("data_parity", assessment.hard_unknown_nodes)
        self.assertEqual(len(assessment.minimal_hitting_sets), 2)
        gap_sets = {frozenset(g.nodes) for g in assessment.minimal_hitting_sets}
        self.assertEqual(
            gap_sets,
            {
                frozenset({"data_parity", "hw_matched_bench"}),
                frozenset({"data_parity", "hw_flops_proxy"}),
            },
        )

    def test_evsi_ranking_prioritizes_split_receipt(self) -> None:
        contract = build_demo_contract()
        assessment = assess_contract(contract)
        self.assertGreaterEqual(len(assessment.ranked_questions), 3)
        top = assessment.ranked_questions[0]
        self.assertEqual(top.action_id, "act_verify_split")
        self.assertTrue(top.uncalibrated)
        self.assertLessEqual(top.evsi_per_cost_low, top.evsi_per_cost)
        self.assertGreaterEqual(top.evsi_per_cost_high, top.evsi_per_cost)

    def test_acquire_deduplicates_sha256_and_promotes_to_conditional(self) -> None:
        contract = build_demo_contract()
        split = build_demo_split_receipt()
        r1, dup1 = acquire_evidence(
            contract,
            [],
            node_id=split["node_id"],
            outcome=TruthState(split["outcome"]),
            source=split["source"],
            summary=split["summary"],
            evidence_type=split["evidence_type"],
            action_id=split["action_id"],
        )
        self.assertFalse(dup1)
        r2, dup2 = acquire_evidence(
            contract,
            [r1],
            node_id=split["node_id"],
            outcome=TruthState(split["outcome"]),
            source=split["source"],
            summary=split["summary"],
            evidence_type=split["evidence_type"],
            action_id=split["action_id"],
        )
        self.assertTrue(dup2)
        self.assertEqual(r1.payload_sha256, r2.payload_sha256)

        ans = emit_answer(contract, [r1])
        self.assertEqual(ans.status, AnswerabilityStatus.CONDITIONALLY_ANSWERABLE)
        self.assertFalse(ans.abstained)
        self.assertTrue(len(ans.assumptions) >= 1)

    def test_full_satisfaction_becomes_answerable(self) -> None:
        contract = build_demo_contract()
        split = build_demo_split_receipt()
        r1, _ = acquire_evidence(
            contract,
            [],
            node_id=split["node_id"],
            outcome=TruthState.SATISFIED,
            source=split["source"],
            summary=split["summary"],
        )
        r2, _ = acquire_evidence(
            contract,
            [r1],
            node_id="hw_matched_bench",
            outcome=TruthState.SATISFIED,
            source="a10g_bench.json",
            summary="Matched A10G latency verified.",
        )
        ans = emit_answer(contract, [r1, r2])
        self.assertEqual(ans.status, AnswerabilityStatus.ANSWERABLE)
        self.assertEqual(ans.assumptions, [])
        self.assertFalse(ans.abstained)

    def test_violated_node_forces_abstention(self) -> None:
        contract = build_demo_contract()
        r_bad, _ = acquire_evidence(
            contract,
            [],
            node_id="data_parity",
            outcome=TruthState.VIOLATED,
            source="audit.log",
            summary="Model B leaked test samples.",
        )
        assessment = assess_contract(contract, [r_bad])
        self.assertEqual(assessment.root_truth, TruthState.VIOLATED)
        self.assertEqual(assessment.status, AnswerabilityStatus.ABSTAIN_MISSING_PREREQUISITES)
        self.assertIn("data_parity", assessment.violated_nodes)

    def test_cycle_detection_raises_validation_error(self) -> None:
        bad = AnswerContract(
            contract_id="cyclic",
            claim="bad",
            domain="test",
            root_id="a",
            decision_stakes=1.0,
            nodes={
                "a": PrerequisiteNode(id="a", kind=NodeKind.AND, label="A", children=("b",)),
                "b": PrerequisiteNode(id="b", kind=NodeKind.OR, label="B", children=("a",)),
            },
        )
        with self.assertRaises(ContractValidationError):
            evaluate_hypergraph(bad)

    def test_mutual_information_non_negative(self) -> None:
        mi = mutual_information_binary(0.5, 0.95, 0.05)
        self.assertGreater(mi, 0.5)
        mi_useless = mutual_information_binary(0.5, 0.5, 0.5)
        self.assertAlmostEqual(mi_useless, 0.0, places=6)

    def test_subsumption_minimality_in_hitting_sets(self) -> None:
        contract = AnswerContract(
            contract_id="subsumption",
            claim="test",
            domain="test",
            root_id="root",
            decision_stakes=5.0,
            nodes={
                "root": PrerequisiteNode(id="root", kind=NodeKind.OR, label="root", children=("b1", "b2")),
                "b1": PrerequisiteNode(id="b1", kind=NodeKind.AND, label="b1", children=("x", "y")),
                "b2": PrerequisiteNode(id="b2", kind=NodeKind.LEAF, label="x", criticality=Criticality.HARD),
                "x": PrerequisiteNode(id="x", kind=NodeKind.LEAF, label="x", criticality=Criticality.HARD),
                "y": PrerequisiteNode(id="y", kind=NodeKind.LEAF, label="y", criticality=Criticality.HARD),
            },
        )
        truths = evaluate_hypergraph(contract)
        gaps = compute_minimal_hitting_sets(contract, truths)
        # b2 is {b2} (size 1) and b1 is {x, y} (size 2), neither subsumes the other
        self.assertEqual(len(gaps), 2)


if __name__ == "__main__":
    unittest.main()
