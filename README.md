<p align="center">
  <img src="assets/logo.png" alt="The Missing Piece logo" width="220" />
</p>

<h1 align="center">The Missing Piece</h1>

<p align="center"><em>Know what you need to know before you answer.</em></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/version-0.1.0-amber.svg" alt="Version 0.1.0" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-3776AB.svg" alt="Python 3.11+" /></a>
  <a href=".github/workflows/ci.yml"><img src="https://github.com/himanshu5trpth/the-missing-piece/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/platforms-Claude%20%7C%20Antigravity%20%7C%20Codex%20%7C%20CLI-4f8cff.svg" alt="Supported Platforms" />
</p>

**The Missing Piece** (`missing` / `/missing`) is a neurosymbolic epistemic gate for AI agents and technical workflows. Instead of guessing when load-bearing facts are missing, it evaluates a typed `AnswerContract` AND/OR prerequisite hypergraph under Kleene 3-valued logic, computes a minimal hitting-set **Gap Map**, ranks the next best question or check by **Expected Value of Sample Information per unit cost (`EVSI / cost`)**, and emits an answer only when the prerequisites hold or remaining assumptions are explicit.

## Why it matters and who benefits

Fluent answers built on unverified assumptions fail silently. **The Missing Piece** forces missing prerequisites into the open before a claim leaves the terminal:

- **Developers and SREs**: Gate incident postmortems, deployment sign-offs, and PR reviews on verified receipts instead of optimistic summaries.
- **Researchers**: Check whether dataset splits, baseline configurations, and hardware controls actually exist before comparing model results.
- **Students and analysts**: See which single missing fact blocks an answer, and ask the highest-value clarifying question first.
- **General users**: Get honest abstentions or clearly labeled conditional answers instead of hidden guesswork.

## How it works

<p align="center">
  <img src="assets/overview.png" alt="The Missing Piece quick overview" width="880" />
</p>

## See it run

<p align="center">
  <img src="assets/demo.gif" alt="The Missing Piece CLI and Epistemic Answerability Dossier walkthrough" width="840" />
</p>

Full terminal output from the demo run is saved in [`assets/demo-transcript.txt`](assets/demo-transcript.txt).

## Platform packages

| Host | Integration | Entry point |
| --- | --- | --- |
| **Claude** | Plugin + Marketplace + MCP | `.claude-plugin/plugin.json`, `skills/missing/SKILL.md` |
| **Antigravity** | Native Skill + Marketplace + MCP | `.agents/plugins/marketplace.json`, `skills/missing/SKILL.md` |
| **ChatGPT / Codex** | Skill + stdio MCP server | `skills/missing/SKILL.md`, `missing mcp` |
| **Local CLI / ZIP** | Python 3.11+ stdlib package | `missing` / `missing.cmd` / `src/missing_cli.py` |

## Install

### Claude
```bash
claude plugin marketplace add https://github.com/himanshu5trpth/the-missing-piece
claude plugin install the-missing-piece
```

### Antigravity
Add `https://github.com/himanshu5trpth/the-missing-piece` in the Antigravity Plugin Manager (reads `.agents/plugins/marketplace.json`), or invoke `/missing` after syncing `skills/missing/SKILL.md`.

### ChatGPT / Codex
```bash
codex mcp add missing -- missing mcp
```
Or copy `skills/missing/` into your Codex skills directory.

### Local pip or direct ZIP
```bash
pip install git+https://github.com/himanshu5trpth/the-missing-piece.git
```
Or download the repository ZIP, unzip it, and run `./missing --help` (Linux/macOS) or `missing.cmd --help` (Windows).

## Quick start

```bash
# 1. Check runtime and SQLite WAL store
missing --no-color doctor

# 2. Run the built-in ML model-comparison fixture (abstains, acquires split receipt, promotes)
missing --dry-run demo --no-color

# 3. Export a dark-mode interactive HTML Epistemic Answerability Dossier
missing --dry-run demo --format html --output dossier.html
```

## Detailed workflow

<p align="center">
  <img src="assets/architecture.png" alt="The Missing Piece full component architecture" width="920" />
</p>

1. **Inputs and Contracts (`models.py`)**: A claim is paired with an `AnswerContract` containing typed `AND`, `OR`, and `LEAF` prerequisite nodes (`HARD` or `CONDITIONAL`) plus permitted `AcquisitionAction`s across `local_test`, `corpus_query`, and `user_clarification`.
2. **Kleene 3-Valued Evaluation (`engine.py`)**: Each node evaluates to `SATISFIED`, `VIOLATED`, or `UNKNOWN`. If any `HARD` prerequisite is `UNKNOWN` or `VIOLATED`, the gate outputs `ABSTAIN_MISSING_PREREQUISITES`.
3. **Minimal Hitting-Set Gap Map (`gaps`)**: An exact subsumption-minimized solver finds the smallest sets of `UNKNOWN` leaves whose verification would satisfy the root contract.
4. **EVSI / Cost Ranker (`rank`)**: Actions are scored by mutual information reduction `I(U; S)` weighted by hitting-set centrality and decision stakes, divided by action cost. When priors are uncalibrated (`prior_interval`), interval bounds `[evsi_low, evsi_high]` are reported alongside the point estimate.
5. **Policy Gate and SQLite WAL Store (`policy.py`, `storage.py`)**: Mutations default to read-only, require a digest-bound `ActionIntent`, enforce workspace path containment, deduplicate evidence receipts by SHA-256, and export canonical JSON-LD (`@context` + `@graph`).
6. **Conditional Answering (`answer`)**: Once `HARD` prerequisites pass, `CONDITIONALLY_ANSWERABLE` outputs explicitly list the remaining `CONDITIONAL` assumptions.

## Commands and options

Global options: `--help`, `--version`, `--config <path>`, `--output <path>`, `--format {text,json,jsonld,markdown,html}`, `--verbose`, `--quiet`, `--dry-run`, `--no-color`.

| Command | Purpose |
| --- | --- |
| `missing doctor` | Check Python 3.11+ runtime and SQLite WAL store health |
| `missing demo` | Run the ML model-comparison fixture end-to-end |
| `missing inspect` | Inspect an `AnswerContract` hypergraph |
| `missing assess` | Evaluate Kleene 3-valued state and answerability status |
| `missing gaps` | Print minimal hitting-set Gap Map |
| `missing rank` | Rank acquisition actions by `EVSI / cost` |
| `missing acquire` | Ingest a SHA-256 deduplicated evidence receipt |
| `missing answer` | Emit verified or assumption-parameterized answer |
| `missing verify` | Verify SQLite WAL integrity |
| `missing export` | Export canonical JSON-LD or HTML dossier |
| `missing mcp` | Start stdio MCP JSON-RPC 2.0 server |
| `missing install-host {claude,antigravity,codex}` | Print host setup instructions |

## Testing

Zero third-party dependencies are required to run the core engine and test suite:

```bash
python -m unittest discover -s tests -v
```

## License

MIT License. Copyright (c) 2026 Himanshu Tripathi. See [LICENSE](LICENSE).
