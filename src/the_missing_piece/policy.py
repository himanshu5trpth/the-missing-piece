"""Security and epistemic policy: read-only default, digest-bound ActionIntent, path containment."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .models import ActionChannel, TruthState


class PolicyViolationError(PermissionError):
    """Raised when an operation violates read-only, budget, or path containment policy."""


@dataclass(frozen=True)
class ActionIntent:
    """Digest-bound authorization intent for mutating belief state or writing artifacts."""

    contract_id: str
    node_id: str
    outcome: TruthState
    payload_sha256: str
    channel: str
    estimated_cost: float
    dry_run: bool
    intent_digest: str

    @classmethod
    def create(
        cls,
        contract_id: str,
        node_id: str,
        outcome: TruthState,
        payload_sha256: str,
        channel: str = ActionChannel.CORPUS_QUERY.value,
        estimated_cost: float = 1.0,
        dry_run: bool = False,
    ) -> "ActionIntent":
        canonical = json.dumps(
            {
                "contract_id": contract_id,
                "node_id": node_id,
                "outcome": outcome.value,
                "payload_sha256": payload_sha256,
                "channel": channel,
                "estimated_cost": round(estimated_cost, 6),
                "dry_run": dry_run,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return cls(
            contract_id=contract_id,
            node_id=node_id,
            outcome=outcome,
            payload_sha256=payload_sha256,
            channel=channel,
            estimated_cost=estimated_cost,
            dry_run=dry_run,
            intent_digest=digest,
        )

    def verify(self) -> bool:
        expected = ActionIntent.create(
            contract_id=self.contract_id,
            node_id=self.node_id,
            outcome=self.outcome,
            payload_sha256=self.payload_sha256,
            channel=self.channel,
            estimated_cost=self.estimated_cost,
            dry_run=self.dry_run,
        )
        return expected.intent_digest == self.intent_digest


@dataclass(frozen=True)
class PolicyConfig:
    """Runtime policy configuration."""

    read_only: bool = True
    max_action_cost: float = 25.0
    allowed_channels: tuple[str, ...] = (
        ActionChannel.LOCAL_TEST.value,
        ActionChannel.CORPUS_QUERY.value,
        ActionChannel.USER_CLARIFICATION.value,
    )


def resolve_safe_path(base_dir: Path, target_path: str | Path) -> Path:
    """Resolve target_path and verify it stays contained within base_dir."""
    base_resolved = base_dir.resolve()
    raw = Path(target_path)
    candidate = raw.resolve() if raw.is_absolute() else (base_resolved / raw).resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise PolicyViolationError(
            f"Path '{target_path}' escapes allowed workspace '{base_resolved}'."
        ) from exc
    return candidate


def authorize_acquisition(
    intent: ActionIntent, policy: PolicyConfig, allow_write: bool = False
) -> None:
    """Verify digest integrity, write permission, channel allowlist, and cost budget."""
    if not intent.verify():
        raise PolicyViolationError(
            "ActionIntent digest verification failed; payload or target may have been altered."
        )
    if policy.read_only and not allow_write and not intent.dry_run:
        raise PolicyViolationError(
            "Workspace is in read-only mode. Pass --dry-run or authorize acquisition."
        )
    if intent.channel not in policy.allowed_channels:
        raise PolicyViolationError(
            f"Acquisition channel '{intent.channel}' is not permitted by policy."
        )
    if intent.estimated_cost > policy.max_action_cost:
        raise PolicyViolationError(
            f"Estimated cost {intent.estimated_cost:.2f} exceeds budget ceiling {policy.max_action_cost:.2f}."
        )
