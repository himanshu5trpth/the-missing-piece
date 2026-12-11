"""Full CLI for The Missing Piece (`missing` / `/missing`)."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .engine import (
    acquire_evidence,
    assess_contract,
    build_demo_contract,
    build_demo_split_receipt,
    compute_payload_sha256,
    emit_answer,
)
from .models import AnswerContract, EvidenceReceipt, TruthState
from .policy import (
    ActionIntent,
    PolicyConfig,
    PolicyViolationError,
    authorize_acquisition,
    resolve_safe_path,
)
from .reports import (
    render_html,
    render_json,
    render_jsonld,
    render_markdown,
    render_text,
)
from .storage import EpistemicStore


DEFAULT_DB_REL = Path(".missing-piece") / "epistemic.db"


def _default_db_path(config_path: str | None) -> Path:
    if config_path:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
        if "db_path" in cfg:
            return Path(cfg["db_path"])
    return Path.cwd() / DEFAULT_DB_REL


def _load_policy(config_path: str | None, read_only: bool = True) -> PolicyConfig:
    if not config_path:
        return PolicyConfig(read_only=read_only)
    cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
    return PolicyConfig(
        read_only=bool(cfg.get("read_only", read_only)),
        max_action_cost=float(cfg.get("max_action_cost", 25.0)),
    )


def _load_contract_from_arg_or_store(
    store: EpistemicStore, contract_file: str | None, contract_id: str | None
) -> AnswerContract:
    if contract_file:
        raw = json.loads(Path(contract_file).read_text(encoding="utf-8"))
        contract = AnswerContract.from_dict(raw)
        return contract
    cid = contract_id or "demo-ml-model-compare-v1"
    loaded = store.load_contract(cid)
    if loaded is not None:
        return loaded
    return build_demo_contract()


def _format_output(
    fmt: str,
    contract: AnswerContract,
    receipts: list[EvidenceReceipt],
    include_answer: bool = False,
    no_color: bool = False,
) -> str:
    assessment = assess_contract(contract, receipts)
    answer = emit_answer(contract, receipts) if include_answer else None
    if fmt == "json":
        return render_json(contract, assessment, receipts, answer)
    if fmt == "jsonld":
        return render_jsonld(contract, assessment, receipts, answer)
    if fmt == "markdown":
        return render_markdown(contract, assessment, receipts, answer)
    if fmt == "html":
        return render_html(contract, assessment, receipts, answer)
    return render_text(contract, assessment, receipts, answer, no_color=no_color)


def _write_or_print(text: str, output_path: str | None, quiet: bool) -> None:
    if output_path:
        target = resolve_safe_path(Path.cwd(), output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        if not quiet:
            print(f"Wrote output dossier to {target}")
    else:
        if not quiet:
            print(text)


def _cmd_doctor(args: argparse.Namespace) -> int:
    db_path = Path(args.db) if args.db else _default_db_path(args.config)
    checks = {
        "python_version": platform.python_version(),
        "python_ok": sys.version_info >= (3, 11),
        "cwd": str(Path.cwd()),
        "db_path": str(db_path),
        "db_exists": db_path.exists(),
        "no_color": args.no_color,
        "status": "HEALTHY",
    }
    if db_path.exists():
        store = EpistemicStore(db_path)
        ok, detail = store.integrity_check()
        checks["sqlite_ok"] = ok
        checks["sqlite_detail"] = detail
        if not ok:
            checks["status"] = "DEGRADED"

    if args.format == "json":
        out = json.dumps(checks, indent=2)
    else:
        badge = "[OK]" if checks["status"] == "HEALTHY" else "[WARN]"
        out = (
            f"The Missing Piece Doctor {badge}\n"
            f"  Python   : {checks['python_version']} (3.11+ required: {'yes' if checks['python_ok'] else 'no'})\n"
            f"  Workspace: {checks['cwd']}\n"
            f"  Store DB : {checks['db_path']} (exists={checks['db_exists']})\n"
            f"  Diagnosis: Epistemic magnifying glass polished and ready."
        )
    _write_or_print(out, args.output, args.quiet)
    return 0 if checks["python_ok"] else 1


def _cmd_demo(args: argparse.Namespace) -> int:
    db_path = Path(args.db) if args.db else _default_db_path(args.config)
    contract = build_demo_contract()
    split_args = build_demo_split_receipt()

    # Stage 1: initial assessment (abstains)
    initial_assessment = assess_contract(contract, [])
    # Stage 2: acquire missing split receipt
    receipt, _ = acquire_evidence(
        contract,
        [],
        node_id=split_args["node_id"],
        outcome=TruthState(split_args["outcome"]),
        source=split_args["source"],
        summary=split_args["summary"],
        evidence_type=split_args["evidence_type"],
        action_id=split_args["action_id"],
    )
    receipts = [receipt]

    if not args.dry_run:
        store = EpistemicStore(db_path)
        store.save_contract(contract)
        store.save_receipt(contract.contract_id, receipt)

    if args.format == "text":
        before = render_text(contract, initial_assessment, [], None, no_color=args.no_color)
        after = _format_output("text", contract, receipts, include_answer=True, no_color=args.no_color)
        sep = "\n" + ("=" * 68) + "\n"
        out = (
            "PHASE 1 :: Initial Epistemic Gate (No Receipts)\n"
            + before
            + sep
            + "PHASE 2 :: After Acquiring Matched Split Receipt\n"
            + after
        )
    else:
        out = _format_output(args.format, contract, receipts, include_answer=True, no_color=args.no_color)

    _write_or_print(out, args.output, args.quiet)
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    db_path = Path(args.db) if args.db else _default_db_path(args.config)
    store = EpistemicStore(db_path) if db_path.exists() else None
    contract = (
        _load_contract_from_arg_or_store(store, args.contract, args.contract_id)
        if store is not None
        else (
            AnswerContract.from_dict(json.loads(Path(args.contract).read_text(encoding="utf-8")))
            if args.contract
            else build_demo_contract()
        )
    )
    if args.format in ("json", "jsonld"):
        out = json.dumps(contract.to_dict(), indent=2)
    else:
        lines = [
            f"Contract : {contract.contract_id} ({contract.domain})",
            f"Claim    : {contract.claim}",
            f"Stakes   : {contract.decision_stakes}",
            f"Root     : {contract.root_id}",
            f"Nodes    : {len(contract.nodes)}",
            f"Actions  : {len(contract.actions)}",
        ]
        out = "\n".join(lines)
    _write_or_print(out, args.output, args.quiet)
    return 0


def _cmd_assess_gaps_rank_answer(args: argparse.Namespace, mode: str) -> int:
    db_path = Path(args.db) if args.db else _default_db_path(args.config)
    store = EpistemicStore(db_path) if db_path.exists() else None
    contract = (
        _load_contract_from_arg_or_store(store, args.contract, args.contract_id)
        if store is not None
        else (
            AnswerContract.from_dict(json.loads(Path(args.contract).read_text(encoding="utf-8")))
            if args.contract
            else build_demo_contract()
        )
    )
    receipts = store.load_receipts(contract.contract_id) if store is not None else []
    assessment = assess_contract(contract, receipts)

    if mode == "gaps" and args.format == "json":
        out = json.dumps(
            {
                "contract_id": contract.contract_id,
                "minimal_hitting_sets": [g.to_dict() for g in assessment.minimal_hitting_sets],
            },
            indent=2,
        )
    elif mode == "rank" and args.format == "json":
        out = json.dumps(
            {
                "contract_id": contract.contract_id,
                "ranked_questions": [q.to_dict() for q in assessment.ranked_questions],
            },
            indent=2,
        )
    else:
        out = _format_output(
            args.format,
            contract,
            receipts,
            include_answer=(mode == "answer"),
            no_color=args.no_color,
        )
    _write_or_print(out, args.output, args.quiet)
    return 0


def _cmd_acquire(args: argparse.Namespace) -> int:
    db_path = Path(args.db) if args.db else _default_db_path(args.config)
    policy = _load_policy(args.config, read_only=False)
    store = EpistemicStore(db_path)
    contract = _load_contract_from_arg_or_store(store, args.contract, args.contract_id)
    receipts = store.load_receipts(contract.contract_id)

    outcome = TruthState(args.outcome)
    payload_str = f"{args.node}|{outcome.value}|{args.source}|{args.summary}"
    digest = compute_payload_sha256(payload_str)
    intent = ActionIntent.create(
        contract_id=contract.contract_id,
        node_id=args.node,
        outcome=outcome,
        payload_sha256=digest,
        channel=args.channel,
        estimated_cost=args.cost,
        dry_run=args.dry_run,
    )
    authorize_acquisition(intent, policy, allow_write=not args.dry_run)

    receipt, is_dup = acquire_evidence(
        contract,
        receipts,
        node_id=args.node,
        outcome=outcome,
        source=args.source,
        summary=args.summary,
        evidence_type=args.evidence_type,
        action_id=args.action_id or "",
        payload=payload_str,
    )
    if not args.dry_run:
        store.save_contract(contract)
        store.save_receipt(contract.contract_id, receipt)

    updated_receipts = receipts if (is_dup or args.dry_run) else [*receipts, receipt]
    if args.format == "json":
        out = json.dumps(
            {
                "receipt": receipt.to_dict(),
                "deduplicated": is_dup,
                "dry_run": args.dry_run,
                "intent_digest": intent.intent_digest,
            },
            indent=2,
        )
    else:
        note = "DEDUPLICATED (already recorded)" if is_dup else ("DRY-RUN preview" if args.dry_run else "RECORDED")
        out = (
            f"Evidence {note}: {receipt.receipt_id} -> {receipt.node_id}={receipt.outcome.value}\n"
            + _format_output(args.format, contract, updated_receipts, include_answer=True, no_color=args.no_color)
        )
    _write_or_print(out, args.output, args.quiet)
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    db_path = Path(args.db) if args.db else _default_db_path(args.config)
    if not db_path.exists():
        msg = f"No SQLite store found at {db_path}. Run `missing demo` or `missing acquire` first."
        _write_or_print(msg, args.output, args.quiet)
        return 1
    store = EpistemicStore(db_path)
    ok, detail = store.integrity_check()
    contracts = store.list_contract_ids()
    payload = {"ok": ok, "detail": detail, "contracts": contracts}
    out = json.dumps(payload, indent=2) if args.format == "json" else f"Store Verify: {'PASS' if ok else 'FAIL'} ({detail}); contracts={len(contracts)}"
    _write_or_print(out, args.output, args.quiet)
    return 0 if ok else 1


def _cmd_export(args: argparse.Namespace) -> int:
    fmt = args.format if args.format != "text" else "jsonld"
    args_copy = argparse.Namespace(**vars(args))
    args_copy.format = fmt
    return _cmd_assess_gaps_rank_answer(args_copy, "answer")


def _cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import serve_stdio

    db_path = Path(args.db) if args.db else _default_db_path(args.config)
    return serve_stdio(db_path)


def _cmd_install_host(args: argparse.Namespace) -> int:
    host = args.host
    snippets = {
        "claude": (
            "Claude Code / Claude Desktop:\n"
            "  claude plugin marketplace add https://github.com/himanshu5trpth/the-missing-piece\n"
            "  claude plugin install the-missing-piece\n"
            "  # Or add MCP server: missing mcp"
        ),
        "antigravity": (
            "Antigravity:\n"
            "  # Add repository or .agents/plugins/marketplace.json in Antigravity Plugin Manager\n"
            "  # Slash command: /missing assess"
        ),
        "codex": (
            "ChatGPT / Codex:\n"
            "  codex mcp add missing -- missing mcp\n"
            "  # Or install skills/missing/SKILL.md into your Codex skills directory"
        ),
    }
    _write_or_print(snippets[host], args.output, args.quiet)
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="Path to JSON policy/runtime config file.")
    common.add_argument("--db", help="Path to SQLite WAL epistemic store.")
    common.add_argument("--output", "-o", help="Write output to file (contained inside workspace).")
    common.add_argument(
        "--format",
        "-f",
        choices=["text", "json", "jsonld", "markdown", "html"],
        default="text",
        help="Output format.",
    )
    common.add_argument("--verbose", "-v", action="store_true", help="Verbose diagnostic output.")
    common.add_argument("--quiet", "-q", action="store_true", help="Suppress stdout output.")
    common.add_argument("--dry-run", action="store_true", help="Preview without writing to SQLite store.")
    common.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    common.add_argument("--contract", help="Path to AnswerContract JSON file.")
    common.add_argument("--contract-id", help="Contract ID stored in SQLite.")

    parser = argparse.ArgumentParser(
        prog="missing",
        parents=[common],
        description="The Missing Piece — Know what you need to know before you answer.",
    )
    parser.add_argument("--version", action="version", version=f"the-missing-piece {__version__}")

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.add_parser("doctor", parents=[common], help="Check Python runtime, workspace, and SQLite WAL store.")
    sub.add_parser("demo", parents=[common], help="Run ML model-comparison epistemic gate demo.")
    sub.add_parser("inspect", parents=[common], help="Inspect an AnswerContract hypergraph.")
    sub.add_parser("assess", parents=[common], help="Evaluate AnswerContract under Kleene 3-valued logic.")
    sub.add_parser("gaps", parents=[common], help="Compute minimal hitting-set Gap Map.")
    sub.add_parser("rank", parents=[common], help="Rank acquisition actions by EVSI / cost.")

    acq = sub.add_parser("acquire", parents=[common], help="Ingest a SHA-256 deduplicated evidence receipt.")
    acq.add_argument("--node", required=True, help="Target leaf prerequisite node ID.")
    acq.add_argument("--outcome", required=True, choices=["SATISFIED", "VIOLATED", "UNKNOWN"])
    acq.add_argument("--source", required=True, help="Evidence source identifier or file.")
    acq.add_argument("--summary", default="Verified prerequisite evidence.", help="Short evidence summary.")
    acq.add_argument("--evidence-type", default="verification_receipt")
    acq.add_argument("--channel", default="corpus_query", choices=["local_test", "corpus_query", "user_clarification"])
    acq.add_argument("--cost", type=float, default=1.0)
    acq.add_argument("--action-id", default="")

    sub.add_parser("answer", parents=[common], help="Emit verified or conditionally parameterized answer.")
    sub.add_parser("verify", parents=[common], help="Verify SQLite WAL store integrity.")
    sub.add_parser("export", parents=[common], help="Export canonical JSON-LD or HTML dossier.")
    sub.add_parser("mcp", parents=[common], help="Start stdio MCP JSON-RPC 2.0 server.")

    ih = sub.add_parser("install-host", parents=[common], help="Print host installation instructions.")
    ih.add_argument("host", choices=["claude", "antigravity", "codex"])

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if os.environ.get("NO_COLOR"):
        args.no_color = True

    cmd = args.command
    if cmd is None:
        parser.print_help()
        return 0

    try:
        if cmd == "doctor":
            return _cmd_doctor(args)
        if cmd == "demo":
            return _cmd_demo(args)
        if cmd == "inspect":
            return _cmd_inspect(args)
        if cmd in ("assess", "gaps", "rank", "answer"):
            return _cmd_assess_gaps_rank_answer(args, cmd)
        if cmd == "acquire":
            return _cmd_acquire(args)
        if cmd == "verify":
            return _cmd_verify(args)
        if cmd == "export":
            return _cmd_export(args)
        if cmd == "mcp":
            return _cmd_mcp(args)
        if cmd == "install-host":
            return _cmd_install_host(args)
    except (PolicyViolationError, ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0
