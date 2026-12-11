"""Neurosymbolic engine: Kleene 3-valued hypergraph, minimal hitting-set gaps, EVSI/cost ranker."""

from __future__ import annotations

import hashlib
import math
from datetime import datetime, timezone
from typing import Iterable

from .models import (
    AcquisitionAction,
    ActionChannel,
    AnswerabilityStatus,
    AnswerContract,
    AssessmentResult,
    ConditionalAnswer,
    Criticality,
    EvidenceReceipt,
    GapSet,
    NodeKind,
    PrerequisiteNode,
    RankedQuestion,
    TruthState,
)


class ContractValidationError(ValueError):
    """Raised when an AnswerContract hypergraph is malformed or cyclic."""


def _clamp_prob(p: float) -> float:
    return max(1e-6, min(1.0 - 1e-6, p))


def binary_entropy(p: float) -> float:
    """Compute Shannon binary entropy H(p) in bits."""
    p = _clamp_prob(p)
    return -(p * math.log2(p) + (1.0 - p) * math.log2(1.0 - p))


def mutual_information_binary(prior_p: float, tpr: float, fpr: float) -> float:
    """Exact mutual information I(U; S) in bits for a binary test with sensitivity=tpr, fpr."""
    p = _clamp_prob(prior_p)
    tpr = _clamp_prob(tpr)
    fpr = _clamp_prob(fpr)
    p_pos = p * tpr + (1.0 - p) * fpr
    p_neg = 1.0 - p_pos
    p_u_given_pos = (p * tpr) / _clamp_prob(p_pos)
    p_u_given_neg = (p * (1.0 - tpr)) / _clamp_prob(p_neg)
    h_prior = binary_entropy(p)
    h_cond = p_pos * binary_entropy(p_u_given_pos) + p_neg * binary_entropy(p_u_given_neg)
    return max(0.0, h_prior - h_cond)


def _apply_receipts(
    contract: AnswerContract, receipts: Iterable[EvidenceReceipt]
) -> dict[str, TruthState]:
    """Overlay latest deduplicated receipts onto leaf node statuses."""
    leaf_states: dict[str, TruthState] = {}
    for node_id, node in contract.nodes.items():
        if node.kind == NodeKind.LEAF:
            leaf_states[node_id] = node.status
    for receipt in receipts:
        if receipt.node_id in leaf_states:
            leaf_states[receipt.node_id] = receipt.outcome
    return leaf_states


def evaluate_hypergraph(
    contract: AnswerContract, receipts: Iterable[EvidenceReceipt] = ()
) -> dict[str, TruthState]:
    """Evaluate every node in the AND/OR hypergraph under Kleene 3-valued logic."""
    if contract.root_id not in contract.nodes:
        raise ContractValidationError(
            f"Root node '{contract.root_id}' not found in contract '{contract.contract_id}'."
        )

    leaf_states = _apply_receipts(contract, receipts)
    memo: dict[str, TruthState] = {}
    visiting: set[str] = set()

    def _eval(node_id: str) -> TruthState:
        if node_id in memo:
            return memo[node_id]
        if node_id in visiting:
            raise ContractValidationError(
                f"Cycle detected at node '{node_id}' in contract '{contract.contract_id}'."
            )
        node = contract.nodes.get(node_id)
        if node is None:
            raise ContractValidationError(
                f"Referenced child node '{node_id}' does not exist in contract."
            )

        if node.kind == NodeKind.LEAF:
            val = leaf_states[node_id]
            memo[node_id] = val
            return val

        if not node.children:
            raise ContractValidationError(
                f"Internal {node.kind.value} node '{node_id}' has no children."
            )

        visiting.add(node_id)
        child_vals = [_eval(cid) for cid in node.children]
        visiting.remove(node_id)

        if node.kind == NodeKind.AND:
            if any(v == TruthState.VIOLATED for v in child_vals):
                val = TruthState.VIOLATED
            elif all(v == TruthState.SATISFIED for v in child_vals):
                val = TruthState.SATISFIED
            else:
                val = TruthState.UNKNOWN
        elif node.kind == NodeKind.OR:
            if any(v == TruthState.SATISFIED for v in child_vals):
                val = TruthState.SATISFIED
            elif all(v == TruthState.VIOLATED for v in child_vals):
                val = TruthState.VIOLATED
            else:
                val = TruthState.UNKNOWN
        else:
            raise ContractValidationError(f"Unsupported node kind: {node.kind}")

        memo[node_id] = val
        return val

    for nid in contract.nodes:
        _eval(nid)
    return memo


def _minimize_sets(families: list[frozenset[str]]) -> list[frozenset[str]]:
    """Keep only inclusion-minimal sets (subsumption reduction)."""
    unique = sorted(set(families), key=lambda s: (len(s), tuple(sorted(s))))
    minimal: list[frozenset[str]] = []
    for candidate in unique:
        if not any(existing.issubset(candidate) for existing in minimal):
            minimal.append(candidate)
    return minimal


def compute_minimal_hitting_sets(
    contract: AnswerContract, node_truths: dict[str, TruthState]
) -> list[GapSet]:
    """Compute exact minimal hitting sets of UNKNOWN leaves needed to satisfy root."""

    def _solve(node_id: str) -> list[frozenset[str]]:
        state = node_truths[node_id]
        node = contract.nodes[node_id]

        if state == TruthState.SATISFIED:
            return [frozenset()]
        if state == TruthState.VIOLATED:
            return []

        if node.kind == NodeKind.LEAF:
            return [frozenset({node_id})]

        if node.kind == NodeKind.AND:
            acc: list[frozenset[str]] = [frozenset()]
            for cid in node.children:
                child_sets = _solve(cid)
                if not child_sets:
                    return []
                combined: list[frozenset[str]] = []
                for left in acc:
                    for right in child_sets:
                        combined.append(left | right)
                acc = _minimize_sets(combined)
            return acc

        if node.kind == NodeKind.OR:
            union_sets: list[frozenset[str]] = []
            for cid in node.children:
                union_sets.extend(_solve(cid))
            return _minimize_sets(union_sets)

        return []

    raw_sets = _solve(contract.root_id)
    gap_sets: list[GapSet] = []
    for s in raw_sets:
        if not s:
            continue
        ordered = tuple(sorted(s))
        hard = tuple(
            nid for nid in ordered if contract.nodes[nid].criticality == Criticality.HARD
        )
        cond = tuple(
            nid
            for nid in ordered
            if contract.nodes[nid].criticality == Criticality.CONDITIONAL
        )
        gap_sets.append(GapSet(nodes=ordered, hard_nodes=hard, conditional_nodes=cond))
    return gap_sets


def _node_centrality(node_id: str, gap_sets: list[GapSet]) -> float:
    """Fraction of minimal hitting sets that include node_id."""
    if not gap_sets:
        return 0.0
    hits = sum(1 for g in gap_sets if node_id in g.nodes)
    return hits / len(gap_sets)


def rank_acquisitions(
    contract: AnswerContract,
    node_truths: dict[str, TruthState],
    gap_sets: list[GapSet],
) -> list[RankedQuestion]:
    """Score permitted acquisition actions by EVSI / cost with interval bounds."""
    ranked: list[RankedQuestion] = []
    for action in contract.actions:
        active_targets = [
            tid
            for tid in action.targets
            if tid in contract.nodes
            and contract.nodes[tid].kind == NodeKind.LEAF
            and node_truths.get(tid) == TruthState.UNKNOWN
        ]
        if not active_targets:
            continue

        evsi_point = 0.0
        evsi_low = 0.0
        evsi_high = 0.0
        uncalibrated = False

        for tid in active_targets:
            node = contract.nodes[tid]
            centrality = max(0.15, _node_centrality(tid, gap_sets))
            crit_weight = 1.0 if node.criticality == Criticality.HARD else 0.65
            stakes = contract.decision_stakes * centrality * crit_weight

            mi_point = mutual_information_binary(
                node.prior_p, action.true_positive_rate, action.false_positive_rate
            )
            evsi_point += stakes * mi_point

            if node.prior_interval is not None:
                uncalibrated = True
                p_lo, p_hi = node.prior_interval
                grid = [p_lo, node.prior_p, p_hi, 0.5]
                in_range = [p for p in grid if p_lo <= p <= p_hi]
                mis = [
                    mutual_information_binary(
                        p, action.true_positive_rate, action.false_positive_rate
                    )
                    for p in in_range
                ]
                evsi_low += stakes * min(mis)
                evsi_high += stakes * max(mis)
            else:
                evsi_low += stakes * mi_point
                evsi_high += stakes * mi_point

        cost = max(action.cost, 1e-6)
        ranked.append(
            RankedQuestion(
                action_id=action.id,
                label=action.label,
                channel=action.channel.value,
                targets=tuple(active_targets),
                cost=action.cost,
                evsi_point=evsi_point,
                evsi_low=evsi_low,
                evsi_high=evsi_high,
                evsi_per_cost=evsi_point / cost,
                evsi_per_cost_low=evsi_low / cost,
                evsi_per_cost_high=evsi_high / cost,
                uncalibrated=uncalibrated,
                prompt_or_command=action.prompt_or_command,
            )
        )

    ranked.sort(key=lambda r: (-r.evsi_per_cost, r.cost, r.action_id))
    return ranked


def assess_contract(
    contract: AnswerContract, receipts: Iterable[EvidenceReceipt] = ()
) -> AssessmentResult:
    """Evaluate an AnswerContract and produce status, gaps, and EVSI-ranked questions."""
    receipt_list = list(receipts)
    node_truths = evaluate_hypergraph(contract, receipt_list)
    root_truth = node_truths[contract.root_id]

    violated_nodes = sorted(
        nid
        for nid, node in contract.nodes.items()
        if node.kind == NodeKind.LEAF and node_truths[nid] == TruthState.VIOLATED
    )
    hard_unknown = sorted(
        nid
        for nid, node in contract.nodes.items()
        if node.kind == NodeKind.LEAF
        and node_truths[nid] == TruthState.UNKNOWN
        and node.criticality == Criticality.HARD
    )
    cond_unknown = sorted(
        nid
        for nid, node in contract.nodes.items()
        if node.kind == NodeKind.LEAF
        and node_truths[nid] == TruthState.UNKNOWN
        and node.criticality == Criticality.CONDITIONAL
    )

    gap_sets = compute_minimal_hitting_sets(contract, node_truths)
    ranked = rank_acquisitions(contract, node_truths, gap_sets)

    if root_truth == TruthState.SATISFIED:
        status = AnswerabilityStatus.ANSWERABLE
        verdict = "All required prerequisite branches are satisfied. Ready to answer."
    elif root_truth == TruthState.VIOLATED:
        status = AnswerabilityStatus.ABSTAIN_MISSING_PREREQUISITES
        verdict = (
            f"Hard prerequisite violated ({', '.join(violated_nodes)}). "
            "Abstaining until contradiction is resolved."
        )
    else:
        # Root is UNKNOWN: check if at least one minimal hitting set contains zero HARD nodes
        can_parameterize = any(len(g.hard_nodes) == 0 for g in gap_sets)
        if can_parameterize and not hard_unknown:
            status = AnswerabilityStatus.CONDITIONALLY_ANSWERABLE
            verdict = (
                "Hard prerequisites satisfied; remaining gaps are conditional assumptions "
                "that can be explicitly parameterized."
            )
        else:
            status = AnswerabilityStatus.ABSTAIN_MISSING_PREREQUISITES
            verdict = (
                f"Missing {len(hard_unknown)} hard prerequisite(s) "
                f"({', '.join(hard_unknown)}). Abstaining before guessing."
            )

    return AssessmentResult(
        contract_id=contract.contract_id,
        claim=contract.claim,
        root_truth=root_truth,
        status=status,
        node_truths=node_truths,
        minimal_hitting_sets=gap_sets,
        violated_nodes=violated_nodes,
        hard_unknown_nodes=hard_unknown,
        conditional_unknown_nodes=cond_unknown,
        ranked_questions=ranked,
        receipt_count=len(receipt_list),
        verdict_note=verdict,
    )


def compute_payload_sha256(payload: str) -> str:
    """Compute canonical SHA-256 hex digest for evidence deduplication."""
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def acquire_evidence(
    contract: AnswerContract,
    existing_receipts: list[EvidenceReceipt],
    node_id: str,
    outcome: TruthState,
    source: str,
    summary: str,
    evidence_type: str = "verification_receipt",
    action_id: str = "",
    payload: str | None = None,
) -> tuple[EvidenceReceipt, bool]:
    """Create and deduplicate an EvidenceReceipt by SHA-256 payload digest."""
    if node_id not in contract.nodes:
        raise ContractValidationError(f"Unknown prerequisite node '{node_id}'.")
    node = contract.nodes[node_id]
    if node.kind != NodeKind.LEAF:
        raise ContractValidationError(
            f"Cannot attach evidence to non-leaf node '{node_id}' ({node.kind.value})."
        )

    canonical_payload = payload if payload is not None else f"{node_id}|{outcome.value}|{source}|{summary}"
    digest = compute_payload_sha256(canonical_payload)

    for existing in existing_receipts:
        if existing.payload_sha256 == digest and existing.node_id == node_id:
            return existing, True

    receipt = EvidenceReceipt(
        receipt_id=f"rcpt-{digest[:12]}",
        node_id=node_id,
        evidence_type=evidence_type,
        outcome=outcome,
        payload_sha256=digest,
        source=source,
        summary=summary,
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        action_id=action_id,
    )
    return receipt, False


def emit_answer(
    contract: AnswerContract, receipts: Iterable[EvidenceReceipt] = ()
) -> ConditionalAnswer:
    """Emit an answer if ANSWERABLE or CONDITIONALLY_ANSWERABLE; otherwise abstain."""
    receipt_list = list(receipts)
    assessment = assess_contract(contract, receipt_list)

    satisfied = sorted(
        nid
        for nid, node in contract.nodes.items()
        if node.kind == NodeKind.LEAF and assessment.node_truths[nid] == TruthState.SATISFIED
    )
    receipt_ids = [r.receipt_id for r in receipt_list]

    if assessment.status == AnswerabilityStatus.ABSTAIN_MISSING_PREREQUISITES:
        top_hint = (
            f" Top next action: {assessment.ranked_questions[0].label} "
            f"(EVSI/cost={assessment.ranked_questions[0].evsi_per_cost:.2f})."
            if assessment.ranked_questions
            else ""
        )
        return ConditionalAnswer(
            contract_id=contract.contract_id,
            status=assessment.status,
            answer_text=(
                f"ABSTAINED: Cannot verify '{contract.claim}'. "
                f"{assessment.verdict_note}{top_hint}"
            ),
            assumptions=[],
            satisfied_nodes=satisfied,
            evidence_receipts=receipt_ids,
            abstained=True,
        )

    base_answer = contract.candidate_answer or f"Claim supported: {contract.claim}"
    if assessment.status == AnswerabilityStatus.ANSWERABLE:
        return ConditionalAnswer(
            contract_id=contract.contract_id,
            status=assessment.status,
            answer_text=base_answer,
            assumptions=[],
            satisfied_nodes=satisfied,
            evidence_receipts=receipt_ids,
            abstained=False,
        )

    # CONDITIONALLY_ANSWERABLE: parameterize by remaining conditional nodes in smallest gap set
    chosen_gap = min(
        (g for g in assessment.minimal_hitting_sets if len(g.hard_nodes) == 0),
        key=lambda g: len(g.nodes),
    )
    assumptions: list[str] = []
    for nid in chosen_gap.conditional_nodes:
        node = contract.nodes[nid]
        text = node.assumption_if_missing or f"Assumes '{node.label}' holds."
        assumptions.append(f"[{nid}] {text}")

    param_text = f"{base_answer} [Conditional on: {'; '.join(assumptions)}]"
    return ConditionalAnswer(
        contract_id=contract.contract_id,
        status=assessment.status,
        answer_text=param_text,
        assumptions=assumptions,
        satisfied_nodes=satisfied,
        evidence_receipts=receipt_ids,
        abstained=False,
    )


def build_demo_contract() -> AnswerContract:
    """Built-in demo fixture: ML model-comparison claim missing split & hardware receipts."""
    nodes = {
        "root_claim": PrerequisiteNode(
            id="root_claim",
            kind=NodeKind.AND,
            label="Valid ML Model Comparison",
            description="Claim that Model B beats Model A on latency-adjusted accuracy.",
            children=("data_parity", "metric_definition", "hardware_branch"),
        ),
        "data_parity": PrerequisiteNode(
            id="data_parity",
            kind=NodeKind.LEAF,
            label="Matched Dataset Split Receipt",
            description="Both models evaluated on identical WidgetBench v2 test split SHA-256.",
            status=TruthState.UNKNOWN,
            criticality=Criticality.HARD,
            required_evidence_type="split_manifest_sha256",
            prior_p=0.52,
            prior_interval=(0.35, 0.70),
            assumption_if_missing="Assumes identical train/test splits across baselines.",
        ),
        "metric_definition": PrerequisiteNode(
            id="metric_definition",
            kind=NodeKind.LEAF,
            label="Pinned Accuracy & CI Formula",
            description="Macro-F1 and 95% bootstrap CI definition verified in eval config.",
            status=TruthState.SATISFIED,
            criticality=Criticality.HARD,
            required_evidence_type="eval_config_hash",
            prior_p=0.95,
        ),
        "hardware_branch": PrerequisiteNode(
            id="hardware_branch",
            kind=NodeKind.OR,
            label="Hardware Latency Comparability",
            description="Either direct matched-SKU latency or normalized FLOPs proxy.",
            children=("hw_matched_bench", "hw_flops_proxy"),
        ),
        "hw_matched_bench": PrerequisiteNode(
            id="hw_matched_bench",
            kind=NodeKind.LEAF,
            label="Matched GPU/CPU Latency Benchmark",
            description="P95 inference latency measured on identical A10G node.",
            status=TruthState.UNKNOWN,
            criticality=Criticality.CONDITIONAL,
            required_evidence_type="latency_benchmark_json",
            prior_p=0.45,
            prior_interval=(0.25, 0.65),
            assumption_if_missing="Assumes Model A and Model B were timed on equivalent GPU SKUs.",
        ),
        "hw_flops_proxy": PrerequisiteNode(
            id="hw_flops_proxy",
            kind=NodeKind.LEAF,
            label="Normalized FLOPs & Memory Bandwidth Proxy",
            description="Theoretical MACs/byte ratio within 10% parity band.",
            status=TruthState.UNKNOWN,
            criticality=Criticality.CONDITIONAL,
            required_evidence_type="flops_profile",
            prior_p=0.60,
            assumption_if_missing="Assumes FLOPs-to-latency scaling is linear across architectures.",
        ),
    }

    actions = [
        AcquisitionAction(
            id="act_verify_split",
            label="Verify WidgetBench v2 split SHA-256 manifest",
            channel=ActionChannel.CORPUS_QUERY,
            targets=("data_parity",),
            cost=1.0,
            true_positive_rate=0.96,
            false_positive_rate=0.02,
            prompt_or_command="missing acquire --node data_parity --outcome SATISFIED --source widgetbench_manifest.json",
            evidence_type="split_manifest_sha256",
        ),
        AcquisitionAction(
            id="act_run_latency_bench",
            label="Run matched A10G P95 latency micro-benchmark",
            channel=ActionChannel.LOCAL_TEST,
            targets=("hw_matched_bench",),
            cost=4.5,
            true_positive_rate=0.94,
            false_positive_rate=0.04,
            prompt_or_command="pytest tests/bench_latency.py --sku a10g",
            evidence_type="latency_benchmark_json",
        ),
        AcquisitionAction(
            id="act_ask_flops_budget",
            label="Ask author for normalized FLOPs/memory table",
            channel=ActionChannel.USER_CLARIFICATION,
            targets=("hw_flops_proxy",),
            cost=2.0,
            true_positive_rate=0.85,
            false_positive_rate=0.08,
            prompt_or_command="Could you share the per-token FLOPs and memory bandwidth table for Model A vs Model B?",
            evidence_type="flops_profile",
        ),
    ]

    return AnswerContract(
        contract_id="demo-ml-model-compare-v1",
        claim="Model B outperforms Model A on latency-adjusted accuracy on WidgetBench v2.",
        domain="ml-evaluation",
        root_id="root_claim",
        decision_stakes=12.0,
        nodes=nodes,
        actions=actions,
        candidate_answer="Model B achieves +2.4 Macro-F1 over Model A on WidgetBench v2 at 1.18x throughput.",
    )


def build_demo_split_receipt() -> dict[str, str]:
    """Return canonical demo acquisition parameters for the missing split receipt."""
    return {
        "node_id": "data_parity",
        "outcome": TruthState.SATISFIED.value,
        "source": "widgetbench_v2_split_manifest.json",
        "summary": "Verified identical 10,000-sample test split SHA-256 (9f86d081884c) for Model A and Model B.",
        "evidence_type": "split_manifest_sha256",
        "action_id": "act_verify_split",
    }
