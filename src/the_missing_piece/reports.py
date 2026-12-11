"""Formatters: rich terminal text, JSON, JSON-LD, Markdown, and dark-mode HTML Dossier."""

from __future__ import annotations

import html
import json
from typing import Any

from .models import (
    AnswerabilityStatus,
    AnswerContract,
    AssessmentResult,
    ConditionalAnswer,
    EvidenceReceipt,
    NodeKind,
    TruthState,
)
from .storage import export_jsonld


def _c(text: str, code: str, no_color: bool) -> str:
    if no_color:
        return text
    return f"\033[{code}m{text}\033[0m"


def _status_badge(status: AnswerabilityStatus, no_color: bool) -> str:
    if status == AnswerabilityStatus.ANSWERABLE:
        return _c("[ANSWERABLE]", "1;32", no_color)
    if status == AnswerabilityStatus.CONDITIONALLY_ANSWERABLE:
        return _c("[CONDITIONALLY_ANSWERABLE]", "1;33", no_color)
    return _c("[ABSTAIN_MISSING_PREREQUISITES]", "1;31", no_color)


def _truth_tag(state: TruthState, no_color: bool) -> str:
    if state == TruthState.SATISFIED:
        return _c("SATISFIED", "32", no_color)
    if state == TruthState.VIOLATED:
        return _c("VIOLATED", "31", no_color)
    return _c("UNKNOWN", "33", no_color)


def render_text(
    contract: AnswerContract,
    assessment: AssessmentResult,
    receipts: list[EvidenceReceipt],
    answer: ConditionalAnswer | None = None,
    no_color: bool = False,
) -> str:
    lines: list[str] = []
    lines.append(
        _c("The Missing Piece", "1;36", no_color)
        + f" :: Epistemic Gate  {_status_badge(assessment.status, no_color)}"
    )
    lines.append(f"Contract : {contract.contract_id} ({contract.domain})")
    lines.append(f"Claim    : {contract.claim}")
    lines.append(f"Verdict  : {assessment.verdict_note}")
    lines.append("")

    lines.append(_c("Prerequisite Hypergraph (Kleene 3-Valued):", "1;37", no_color))
    for nid, node in contract.nodes.items():
        t = _truth_tag(assessment.node_truths[nid], no_color)
        crit = f" [{node.criticality.value}]" if node.kind == NodeKind.LEAF else ""
        lines.append(f"  - {nid} ({node.kind.value}{crit}): {t} -- {node.label}")

    lines.append("")
    lines.append(_c("Minimal Hitting-Set Gap Map:", "1;37", no_color))
    if not assessment.minimal_hitting_sets:
        lines.append("  (No unresolved gaps. Your epistemic luggage is packed.)")
    else:
        for idx, g in enumerate(assessment.minimal_hitting_sets, 1):
            lines.append(
                f"  Gap Set #{idx} (size={len(g.nodes)}): {', '.join(g.nodes)}"
            )

    lines.append("")
    lines.append(_c("Question Worth Asking / Evidence Shopping List (EVSI / cost):", "1;37", no_color))
    if not assessment.ranked_questions:
        lines.append("  (No pending acquisition actions.)")
    else:
        for idx, q in enumerate(assessment.ranked_questions, 1):
            bounds = (
                f" [range {q.evsi_per_cost_low:.2f}..{q.evsi_per_cost_high:.2f}]"
                if q.uncalibrated
                else ""
            )
            lines.append(
                f"  #{idx} [{q.channel}] {q.label}\n"
                f"      EVSI/cost={q.evsi_per_cost:.2f}{bounds} | cost={q.cost:.1f} | targets={','.join(q.targets)}\n"
                f"      Next: {q.prompt_or_command}"
            )

    if receipts:
        lines.append("")
        lines.append(_c(f"SHA-256 Evidence Receipts ({len(receipts)}):", "1;37", no_color))
        for r in receipts:
            lines.append(
                f"  - {r.receipt_id} -> {r.node_id}={r.outcome.value} "
                f"(sha256:{r.payload_sha256[:12]}...) [{r.source}]"
            )

    if answer is not None:
        lines.append("")
        lines.append(_c("Emitted Answer:", "1;37", no_color))
        lines.append(f"  {answer.answer_text}")
        if answer.assumptions:
            lines.append("  Parameterized Assumptions:")
            for a in answer.assumptions:
                lines.append(f"    * {a}")

    return "\n".join(lines)


def render_markdown(
    contract: AnswerContract,
    assessment: AssessmentResult,
    receipts: list[EvidenceReceipt],
    answer: ConditionalAnswer | None = None,
) -> str:
    lines: list[str] = [
        f"# Epistemic Answerability Dossier: `{contract.contract_id}`",
        "",
        f"- **Status:** `{assessment.status.value}`",
        f"- **Claim:** {contract.claim}",
        f"- **Verdict:** {assessment.verdict_note}",
        "",
        "## Prerequisite Hypergraph",
        "",
        "| Node | Kind | Criticality | Truth | Label |",
        "| --- | --- | --- | --- | --- |",
    ]
    for nid, node in contract.nodes.items():
        crit = node.criticality.value if node.kind == NodeKind.LEAF else "-"
        lines.append(
            f"| `{nid}` | `{node.kind.value}` | `{crit}` | `{assessment.node_truths[nid].value}` | {node.label} |"
        )

    lines.extend(["", "## Minimal Hitting-Set Gap Map", ""])
    if not assessment.minimal_hitting_sets:
        lines.append("_No unresolved gaps._")
    else:
        for i, g in enumerate(assessment.minimal_hitting_sets, 1):
            lines.append(f"{i}. `{', '.join(g.nodes)}` (hard: `{', '.join(g.hard_nodes) or 'none'}`)")

    lines.extend(["", "## Evidence Shopping List (EVSI / cost)", ""])
    if not assessment.ranked_questions:
        lines.append("_No pending actions._")
    else:
        lines.append("| Rank | Channel | Action | EVSI/cost | Bounds | Cost |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for i, q in enumerate(assessment.ranked_questions, 1):
            bounds = f"{q.evsi_per_cost_low:.2f}..{q.evsi_per_cost_high:.2f}" if q.uncalibrated else "calibrated"
            lines.append(
                f"| #{i} | `{q.channel}` | {q.label} | `{q.evsi_per_cost:.2f}` | {bounds} | `{q.cost:.1f}` |"
            )

    if answer is not None:
        lines.extend(["", "## Emitted Answer", "", f"> {answer.answer_text}", ""])
        if answer.assumptions:
            lines.append("### Parameterized Assumptions")
            for a in answer.assumptions:
                lines.append(f"- {a}")

    return "\n".join(lines)


def render_json(
    contract: AnswerContract,
    assessment: AssessmentResult,
    receipts: list[EvidenceReceipt],
    answer: ConditionalAnswer | None = None,
) -> str:
    payload: dict[str, Any] = {
        "contract": contract.to_dict(),
        "assessment": assessment.to_dict(),
        "receipts": [r.to_dict() for r in receipts],
    }
    if answer is not None:
        payload["answer"] = answer.to_dict()
    return json.dumps(payload, indent=2)


def render_jsonld(
    contract: AnswerContract,
    assessment: AssessmentResult,
    receipts: list[EvidenceReceipt],
    answer: ConditionalAnswer | None = None,
) -> str:
    return json.dumps(export_jsonld(contract, assessment, receipts, answer), indent=2)


def render_html(
    contract: AnswerContract,
    assessment: AssessmentResult,
    receipts: list[EvidenceReceipt],
    answer: ConditionalAnswer | None = None,
) -> str:
    """Render self-contained dark-mode interactive HTML Epistemic Answerability Dossier."""
    status_cls = {
        AnswerabilityStatus.ANSWERABLE: "status-ok",
        AnswerabilityStatus.CONDITIONALLY_ANSWERABLE: "status-warn",
        AnswerabilityStatus.ABSTAIN_MISSING_PREREQUISITES: "status-stop",
    }[assessment.status]

    node_rows = []
    for nid, node in contract.nodes.items():
        truth = assessment.node_truths[nid].value
        badge = "badge-ok" if truth == "SATISFIED" else ("badge-bad" if truth == "VIOLATED" else "badge-unk")
        crit = node.criticality.value if node.kind == NodeKind.LEAF else "GATE"
        node_rows.append(
            f"<tr data-truth='{html.escape(truth)}'>"
            f"<td><code>{html.escape(nid)}</code></td>"
            f"<td>{html.escape(node.kind.value)}</td>"
            f"<td>{html.escape(crit)}</td>"
            f"<td><span class='badge {badge}'>{html.escape(truth)}</span></td>"
            f"<td>{html.escape(node.label)}</td>"
            f"</tr>"
        )

    gap_items = []
    for i, g in enumerate(assessment.minimal_hitting_sets, 1):
        chips = " ".join(f"<span class='chip'>{html.escape(n)}</span>" for n in g.nodes)
        gap_items.append(f"<li><strong>Minimal Set #{i}:</strong> {chips}</li>")
    gaps_html = "<ul>" + "".join(gap_items) + "</ul>" if gap_items else "<p class='muted'>Zero unresolved gaps.</p>"

    rank_rows = []
    for i, q in enumerate(assessment.ranked_questions, 1):
        bounds = (
            f"{q.evsi_per_cost_low:.2f} .. {q.evsi_per_cost_high:.2f}"
            if q.uncalibrated
            else "calibrated"
        )
        rank_rows.append(
            f"<tr>"
            f"<td>#{i}</td>"
            f"<td><span class='chip'>{html.escape(q.channel)}</span></td>"
            f"<td><strong>{html.escape(q.label)}</strong><div class='muted small'>{html.escape(q.prompt_or_command)}</div></td>"
            f"<td><code>{q.evsi_per_cost:.2f}</code></td>"
            f"<td>{html.escape(bounds)}</td>"
            f"<td>{q.cost:.1f}</td>"
            f"</tr>"
        )

    receipt_rows = []
    for r in receipts:
        receipt_rows.append(
            f"<tr>"
            f"<td><code>{html.escape(r.receipt_id)}</code></td>"
            f"<td><code>{html.escape(r.node_id)}</code></td>"
            f"<td>{html.escape(r.outcome.value)}</td>"
            f"<td><code>{html.escape(r.payload_sha256[:16])}...</code></td>"
            f"<td>{html.escape(r.source)}</td>"
            f"</tr>"
        )

    answer_block = ""
    if answer is not None:
        assump_html = (
            "<ul>" + "".join(f"<li>{html.escape(a)}</li>" for a in answer.assumptions) + "</ul>"
            if answer.assumptions
            else "<p class='muted'>No unverified conditional assumptions.</p>"
        )
        answer_block = f"""
        <section class="card">
          <h2>Conditional Answer Output</h2>
          <p class="answer-box">{html.escape(answer.answer_text)}</p>
          <h3>Parameterized Assumptions</h3>
          {assump_html}
        </section>
        """

    jsonld_preview = html.escape(render_jsonld(contract, assessment, receipts, answer))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>The Missing Piece — Epistemic Answerability Dossier</title>
<style>
  :root {{
    --bg: #0b1020; --panel: #131a2e; --border: #26314f; --text: #e6ecf8;
    --muted: #93a4c4; --cobalt: #4f8cff; --amber: #f5a623; --green: #2ecc71; --red: #ff5c6c;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, sans-serif; background: var(--bg); color: var(--text); padding: 28px; }}
  .wrap {{ max-width: 1080px; margin: 0 auto; }}
  header {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; border-bottom: 1px solid var(--border); padding-bottom: 18px; margin-bottom: 22px; }}
  h1 {{ margin: 0; font-size: 1.55rem; color: #fff; }}
  .tagline {{ color: var(--muted); font-size: 0.92rem; margin-top: 4px; }}
  .pill {{ padding: 8px 14px; border-radius: 999px; font-weight: 700; font-size: 0.85rem; letter-spacing: 0.04em; }}
  .status-ok {{ background: rgba(46,204,113,0.16); color: var(--green); border: 1px solid var(--green); }}
  .status-warn {{ background: rgba(245,166,35,0.16); color: var(--amber); border: 1px solid var(--amber); }}
  .status-stop {{ background: rgba(255,92,108,0.16); color: var(--red); border: 1px solid var(--red); }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; margin-bottom: 20px; }}
  .kpi {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }}
  .kpi .label {{ color: var(--muted); font-size: 0.8rem; text-transform: uppercase; }}
  .kpi .val {{ font-size: 1.4rem; font-weight: 700; margin-top: 4px; color: var(--cobalt); }}
  .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin-bottom: 18px; }}
  h2 {{ margin-top: 0; font-size: 1.12rem; color: #dbe7ff; }}
  h3 {{ font-size: 0.96rem; color: var(--amber); margin-bottom: 8px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
  th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); vertical-align: top; }}
  th {{ color: var(--muted); font-weight: 600; font-size: 0.8rem; text-transform: uppercase; }}
  .badge {{ padding: 3px 8px; border-radius: 6px; font-size: 0.76rem; font-weight: 700; }}
  .badge-ok {{ background: rgba(46,204,113,0.18); color: var(--green); }}
  .badge-unk {{ background: rgba(245,166,35,0.18); color: var(--amber); }}
  .badge-bad {{ background: rgba(255,92,108,0.18); color: var(--red); }}
  .chip {{ display: inline-block; padding: 2px 8px; border-radius: 6px; background: rgba(79,140,255,0.16); color: #9fc1ff; font-size: 0.8rem; margin-right: 4px; }}
  .muted {{ color: var(--muted); }}
  .small {{ font-size: 0.8rem; margin-top: 4px; }}
  .answer-box {{ background: #0e1528; border-left: 4px solid var(--amber); padding: 12px 14px; border-radius: 6px; font-size: 0.98rem; line-height: 1.5; }}
  .tabs {{ display: flex; gap: 8px; margin-bottom: 12px; }}
  .tab-btn {{ background: #1a233d; color: var(--text); border: 1px solid var(--border); padding: 6px 12px; border-radius: 8px; cursor: pointer; font-size: 0.82rem; }}
  .tab-btn.active {{ background: var(--cobalt); color: #fff; border-color: var(--cobalt); }}
  pre {{ background: #080c18; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 0.78rem; color: #b8c7e6; max-height: 280px; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>The Missing Piece :: Epistemic Answerability Dossier</h1>
      <div class="tagline">Know what you need to know before you answer. Contract: <code>{html.escape(contract.contract_id)}</code></div>
    </div>
    <span class="pill {status_cls}">{html.escape(assessment.status.value)}</span>
  </header>

  <section class="card">
    <h2>Claim Under Review</h2>
    <p>{html.escape(contract.claim)}</p>
    <p class="muted">{html.escape(assessment.verdict_note)}</p>
  </section>

  <div class="grid">
    <div class="kpi"><div class="label">Root Truth (Kleene)</div><div class="val">{html.escape(assessment.root_truth.value)}</div></div>
    <div class="kpi"><div class="label">Minimal Gap Sets</div><div class="val">{len(assessment.minimal_hitting_sets)}</div></div>
    <div class="kpi"><div class="label">Hard Unknowns</div><div class="val">{len(assessment.hard_unknown_nodes)}</div></div>
    <div class="kpi"><div class="label">SHA-256 Receipts</div><div class="val">{len(receipts)}</div></div>
  </div>

  {answer_block}

  <section class="card">
    <h2>Prerequisite Hypergraph</h2>
    <div class="tabs">
      <button class="tab-btn active" onclick="filterNodes('ALL', this)">All</button>
      <button class="tab-btn" onclick="filterNodes('UNKNOWN', this)">Unknown Only</button>
      <button class="tab-btn" onclick="filterNodes('SATISFIED', this)">Satisfied Only</button>
    </div>
    <table id="nodes-table">
      <thead><tr><th>Node</th><th>Kind</th><th>Criticality</th><th>Truth</th><th>Prerequisite</th></tr></thead>
      <tbody>{"".join(node_rows)}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>Minimal Hitting-Set Gap Map</h2>
    {gaps_html}
  </section>

  <section class="card">
    <h2>Question Worth Asking :: EVSI / Cost Shopping List</h2>
    <table>
      <thead><tr><th>Rank</th><th>Channel</th><th>Acquisition Action</th><th>EVSI/cost</th><th>Uncalibrated Bounds</th><th>Cost</th></tr></thead>
      <tbody>{"".join(rank_rows) if rank_rows else "<tr><td colspan='6' class='muted'>No pending actions.</td></tr>"}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>SHA-256 Receipt Ledger</h2>
    <table>
      <thead><tr><th>Receipt ID</th><th>Node</th><th>Outcome</th><th>SHA-256</th><th>Source</th></tr></thead>
      <tbody>{"".join(receipt_rows) if receipt_rows else "<tr><td colspan='5' class='muted'>No receipts ingested yet.</td></tr>"}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>Canonical JSON-LD Snapshot</h2>
    <pre>{jsonld_preview}</pre>
  </section>
</div>
<script>
function filterNodes(truth, btn) {{
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('#nodes-table tbody tr').forEach(row => {{
    row.style.display = (truth === 'ALL' || row.dataset.truth === truth) ? '' : 'none';
  }});
}}
</script>
</body>
</html>
"""
