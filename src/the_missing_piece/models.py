"""Typed data models for AnswerContract hypergraphs, Kleene logic, gaps, and EVSI."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class TruthState(str, Enum):
    """Kleene 3-valued truth states for prerequisite evaluation."""

    SATISFIED = "SATISFIED"
    VIOLATED = "VIOLATED"
    UNKNOWN = "UNKNOWN"


class AnswerabilityStatus(str, Enum):
    """Epistemic gate decision for an AnswerContract."""

    ANSWERABLE = "ANSWERABLE"
    CONDITIONALLY_ANSWERABLE = "CONDITIONALLY_ANSWERABLE"
    ABSTAIN_MISSING_PREREQUISITES = "ABSTAIN_MISSING_PREREQUISITES"


class NodeKind(str, Enum):
    """Node types in the typed AND/OR prerequisite hypergraph."""

    AND = "AND"
    OR = "OR"
    LEAF = "LEAF"


class Criticality(str, Enum):
    """Whether a leaf prerequisite is hard-blocking or parameterizable as an assumption."""

    HARD = "HARD"
    CONDITIONAL = "CONDITIONAL"


class ActionChannel(str, Enum):
    """Permitted acquisition channels for resolving missing prerequisites."""

    LOCAL_TEST = "local_test"
    CORPUS_QUERY = "corpus_query"
    USER_CLARIFICATION = "user_clarification"


@dataclass(frozen=True)
class PrerequisiteNode:
    """A node in the AnswerContract AND/OR prerequisite hypergraph."""

    id: str
    kind: NodeKind
    label: str
    description: str = ""
    children: tuple[str, ...] = ()
    status: TruthState = TruthState.UNKNOWN
    criticality: Criticality = Criticality.HARD
    required_evidence_type: str = "verification_receipt"
    prior_p: float = 0.5
    prior_interval: tuple[float, float] | None = None
    assumption_if_missing: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["kind"] = self.kind.value
        data["status"] = self.status.value
        data["criticality"] = self.criticality.value
        data["children"] = list(self.children)
        if self.prior_interval is not None:
            data["prior_interval"] = list(self.prior_interval)
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PrerequisiteNode":
        interval = raw.get("prior_interval")
        return cls(
            id=str(raw["id"]),
            kind=NodeKind(raw["kind"]),
            label=str(raw["label"]),
            description=str(raw.get("description", "")),
            children=tuple(raw.get("children", ())),
            status=TruthState(raw.get("status", TruthState.UNKNOWN.value)),
            criticality=Criticality(raw.get("criticality", Criticality.HARD.value)),
            required_evidence_type=str(raw.get("required_evidence_type", "verification_receipt")),
            prior_p=float(raw.get("prior_p", 0.5)),
            prior_interval=(float(interval[0]), float(interval[1])) if interval else None,
            assumption_if_missing=str(raw.get("assumption_if_missing", "")),
        )


@dataclass(frozen=True)
class AcquisitionAction:
    """A candidate action that can resolve one or more UNKNOWN leaf prerequisites."""

    id: str
    label: str
    channel: ActionChannel
    targets: tuple[str, ...]
    cost: float
    true_positive_rate: float = 0.92
    false_positive_rate: float = 0.05
    prompt_or_command: str = ""
    evidence_type: str = "verification_receipt"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["channel"] = self.channel.value
        data["targets"] = list(self.targets)
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AcquisitionAction":
        return cls(
            id=str(raw["id"]),
            label=str(raw["label"]),
            channel=ActionChannel(raw["channel"]),
            targets=tuple(raw.get("targets", ())),
            cost=float(raw["cost"]),
            true_positive_rate=float(raw.get("true_positive_rate", 0.92)),
            false_positive_rate=float(raw.get("false_positive_rate", 0.05)),
            prompt_or_command=str(raw.get("prompt_or_command", "")),
            evidence_type=str(raw.get("evidence_type", "verification_receipt")),
        )


@dataclass(frozen=True)
class EvidenceReceipt:
    """Immutable, SHA-256 deduplicated evidence receipt for a prerequisite."""

    receipt_id: str
    node_id: str
    evidence_type: str
    outcome: TruthState
    payload_sha256: str
    source: str
    summary: str
    timestamp_utc: str
    action_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["outcome"] = self.outcome.value
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EvidenceReceipt":
        return cls(
            receipt_id=str(raw["receipt_id"]),
            node_id=str(raw["node_id"]),
            evidence_type=str(raw["evidence_type"]),
            outcome=TruthState(raw["outcome"]),
            payload_sha256=str(raw["payload_sha256"]),
            source=str(raw["source"]),
            summary=str(raw["summary"]),
            timestamp_utc=str(raw["timestamp_utc"]),
            action_id=str(raw.get("action_id", "")),
        )


@dataclass
class AnswerContract:
    """Typed AnswerContract hypergraph with candidate acquisition actions."""

    contract_id: str
    claim: str
    domain: str
    root_id: str
    decision_stakes: float
    nodes: dict[str, PrerequisiteNode] = field(default_factory=dict)
    actions: list[AcquisitionAction] = field(default_factory=list)
    candidate_answer: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_id": self.contract_id,
            "claim": self.claim,
            "domain": self.domain,
            "root_id": self.root_id,
            "decision_stakes": self.decision_stakes,
            "candidate_answer": self.candidate_answer,
            "nodes": {k: v.to_dict() for k, v in self.nodes.items()},
            "actions": [a.to_dict() for a in self.actions],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AnswerContract":
        nodes_raw = raw.get("nodes", {})
        nodes = {k: PrerequisiteNode.from_dict(v) for k, v in nodes_raw.items()}
        actions = [AcquisitionAction.from_dict(a) for a in raw.get("actions", [])]
        return cls(
            contract_id=str(raw["contract_id"]),
            claim=str(raw["claim"]),
            domain=str(raw.get("domain", "general")),
            root_id=str(raw["root_id"]),
            decision_stakes=float(raw.get("decision_stakes", 10.0)),
            nodes=nodes,
            actions=actions,
            candidate_answer=str(raw.get("candidate_answer", "")),
        )


@dataclass(frozen=True)
class GapSet:
    """A minimal hitting set of missing leaf prerequisites needed to satisfy the root."""

    nodes: tuple[str, ...]
    hard_nodes: tuple[str, ...]
    conditional_nodes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": list(self.nodes),
            "hard_nodes": list(self.hard_nodes),
            "conditional_nodes": list(self.conditional_nodes),
            "size": len(self.nodes),
        }


@dataclass(frozen=True)
class RankedQuestion:
    """An acquisition action scored by Expected Value of Sample Information per unit cost."""

    action_id: str
    label: str
    channel: str
    targets: tuple[str, ...]
    cost: float
    evsi_point: float
    evsi_low: float
    evsi_high: float
    evsi_per_cost: float
    evsi_per_cost_low: float
    evsi_per_cost_high: float
    uncalibrated: bool
    prompt_or_command: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "label": self.label,
            "channel": self.channel,
            "targets": list(self.targets),
            "cost": round(self.cost, 4),
            "evsi_point": round(self.evsi_point, 4),
            "evsi_low": round(self.evsi_low, 4),
            "evsi_high": round(self.evsi_high, 4),
            "evsi_per_cost": round(self.evsi_per_cost, 4),
            "evsi_per_cost_low": round(self.evsi_per_cost_low, 4),
            "evsi_per_cost_high": round(self.evsi_per_cost_high, 4),
            "uncalibrated": self.uncalibrated,
            "prompt_or_command": self.prompt_or_command,
        }


@dataclass(frozen=True)
class AssessmentResult:
    """Full epistemic assessment of an AnswerContract under current beliefs."""

    contract_id: str
    claim: str
    root_truth: TruthState
    status: AnswerabilityStatus
    node_truths: dict[str, TruthState]
    minimal_hitting_sets: list[GapSet]
    violated_nodes: list[str]
    hard_unknown_nodes: list[str]
    conditional_unknown_nodes: list[str]
    ranked_questions: list[RankedQuestion]
    receipt_count: int
    verdict_note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_id": self.contract_id,
            "claim": self.claim,
            "root_truth": self.root_truth.value,
            "status": self.status.value,
            "node_truths": {k: v.value for k, v in self.node_truths.items()},
            "minimal_hitting_sets": [g.to_dict() for g in self.minimal_hitting_sets],
            "violated_nodes": self.violated_nodes,
            "hard_unknown_nodes": self.hard_unknown_nodes,
            "conditional_unknown_nodes": self.conditional_unknown_nodes,
            "ranked_questions": [q.to_dict() for q in self.ranked_questions],
            "receipt_count": self.receipt_count,
            "verdict_note": self.verdict_note,
        }


@dataclass(frozen=True)
class ConditionalAnswer:
    """Answer output parameterized by remaining unverified conditional assumptions."""

    contract_id: str
    status: AnswerabilityStatus
    answer_text: str
    assumptions: list[str]
    satisfied_nodes: list[str]
    evidence_receipts: list[str]
    abstained: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_id": self.contract_id,
            "status": self.status.value,
            "answer_text": self.answer_text,
            "assumptions": self.assumptions,
            "satisfied_nodes": self.satisfied_nodes,
            "evidence_receipts": self.evidence_receipts,
            "abstained": self.abstained,
        }
