---
name: the-missing-piece
description: Neurosymbolic epistemic gate that evaluates AnswerContract AND/OR prerequisites under Kleene 3-valued logic, computes minimal hitting-set Gap Maps, ranks evidence acquisition by EVSI/cost, and emits conditional answers only when prerequisites hold. Trigger with `/missing`, `missing`, `epistemic gate`, `what is missing before answering`, or `EVSI gap map`.
---

# The Missing Piece (`/missing`)

> *Know what you need to know before you answer.*

Before emitting a confident claim, **The Missing Piece** checks whether the load-bearing prerequisites actually exist.

## Workflow

1. **Assess (`missing assess`)**: Evaluate the typed `AnswerContract` AND/OR hypergraph under Kleene 3-valued logic (`SATISFIED`, `VIOLATED`, `UNKNOWN`).
   - Output `ABSTAIN_MISSING_PREREQUISITES` if any `HARD` prerequisite is missing or violated.
   - Output `CONDITIONALLY_ANSWERABLE` if all `HARD` prerequisites pass and remaining `UNKNOWN` branches are `CONDITIONAL`.
   - Output `ANSWERABLE` when a full branch is `SATISFIED`.
2. **Map Gaps (`missing gaps`)**: Compute exact minimal hitting sets over unresolved AND/OR branches.
3. **Rank Questions (`missing rank`)**: Score permitted acquisition actions (`local_test`, `corpus_query`, `user_clarification`) by `EVSI / cost` with interval bounds for uncalibrated priors.
4. **Acquire Evidence (`missing acquire`)**: Verify digest-bound `ActionIntent`, deduplicate receipts by SHA-256, and persist to SQLite WAL.
5. **Emit Answer (`missing answer`)**: Emit an unconditional answer or a conditional answer explicitly parameterized by remaining assumptions.

## CLI & Slash Usage

- Terminal: `missing demo`, `missing assess`, `missing gaps`, `missing rank`, `missing acquire --node <id> --outcome SATISFIED --source <src>`, `missing answer --format html --output dossier.html`
- Slash command: `/missing assess`, `/missing rank`, `/missing answer`
- MCP server: `missing mcp` (stdio JSON-RPC 2.0)

## Bundled Helpers & References

- `scripts/assess_contract.py`: Standalone runner for assessing any contract JSON file.
- `assets/ml-compare-contract.json`: Ready-to-use `AnswerContract` JSON fixture for ML model comparison.
- `references/worked-example.md`: Worked input/output pair showing `ABSTAIN_MISSING_PREREQUISITES` -> `acquire` -> `CONDITIONALLY_ANSWERABLE`.
