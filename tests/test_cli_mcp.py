"""Unit tests for CLI subcommands, HTML/Markdown/JSON-LD outputs, and stdio MCP server."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from the_missing_piece.cli import main
from the_missing_piece.mcp_server import MissingMCPServer


class TestCliAndMcp(unittest.TestCase):
    def test_cli_doctor_and_dry_run_demo(self) -> None:
        self.assertEqual(main(["--no-color", "doctor", "--quiet"]), 0)
        self.assertEqual(main(["--dry-run", "demo", "--no-color", "--quiet"]), 0)

    def test_cli_html_dossier_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "dossier.html"
            # Run inside tmp cwd via relative path check
            orig = Path.cwd()
            try:
                import os

                os.chdir(tmp)
                rc = main(["--dry-run", "demo", "--format", "html", "--output", "dossier.html", "--quiet"])
                self.assertEqual(rc, 0)
                content = out_file.read_text(encoding="utf-8")
                self.assertIn("Epistemic Answerability Dossier", content)
                self.assertIn("CONDITIONALLY_ANSWERABLE", content)
            finally:
                import os

                os.chdir(orig)

    def test_cli_install_host(self) -> None:
        for host in ("claude", "antigravity", "codex"):
            self.assertEqual(main(["install-host", host, "--quiet"]), 0)

    def test_mcp_initialize_list_and_call(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            server = MissingMCPServer(Path(tmp) / "mcp.db")
            init_resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            self.assertIsNotNone(init_resp)
            self.assertEqual(init_resp["result"]["serverInfo"]["name"], "the-missing-piece")

            list_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = [t["name"] for t in list_resp["result"]["tools"]]
            self.assertIn("assess_contract", tool_names)
            self.assertIn("acquire_evidence", tool_names)

            call_resp = server.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "assess_contract", "arguments": {}},
                }
            )
            self.assertFalse(call_resp["result"]["isError"])
            payload = json.loads(call_resp["result"]["content"][0]["text"])
            self.assertEqual(payload["status"], "ABSTAIN_MISSING_PREREQUISITES")


if __name__ == "__main__":
    unittest.main()
