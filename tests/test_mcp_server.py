"""Stdio MCP contract tests for `shipgate-mcp` (`gltf_shipgate.mcp_server`)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gltf_shipgate.mcp_server import audit_and_plan, render_diff
from tests.fixtures import contract, write_glb

ROOT = Path(__file__).resolve().parents[1]


class ShipgateMcpTests(unittest.TestCase):
    def test_stdio_initialize_list_and_audit_and_plan_pass_and_fail(self) -> None:
        with tempfile.TemporaryDirectory(prefix="shipgate-mcp-test-") as tmp:
            folder = Path(tmp)
            asset_ok = folder / "box.glb"
            write_glb(asset_ok)
            contract_ok = folder / "ok.contract.json"
            contract_ok.write_text(json.dumps(contract()), encoding="utf-8")

            policy_1000x = contract()
            policy_1000x["dimensions_m"]["expected"] = [0.001, 0.002, 0.003]
            contract_bad = folder / "bad.contract.json"
            contract_bad.write_text(json.dumps(policy_1000x), encoding="utf-8")

            before_bytes = asset_ok.read_bytes()

            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "shipgate_audit_and_plan",
                        "arguments": {"asset_path": str(asset_ok), "contract_path": str(contract_ok)},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "shipgate_audit_and_plan",
                        "arguments": {"asset_path": str(asset_ok), "contract_path": str(contract_bad)},
                    },
                },
            ]
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "gltf_shipgate.mcp_server"],
                cwd=ROOT,
                input="\n".join(json.dumps(r) for r in requests) + "\n",
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(asset_ok.read_bytes(), before_bytes)

            responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(len(responses), 4)
            self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "shipgate-mcp")

            tool_names = [t["name"] for t in responses[1]["result"]["tools"]]
            self.assertEqual(tool_names, ["shipgate_audit_and_plan", "glstage_render_diff"])

            pass_res = responses[2]["result"]["structuredContent"]
            self.assertEqual(pass_res["status"], "pass")
            self.assertEqual(pass_res["exit_code"], 0)
            self.assertFalse(pass_res["repair_plan"]["needs_repair"])

            fail_res = responses[3]["result"]["structuredContent"]
            self.assertEqual(fail_res["status"], "fail")
            self.assertEqual(fail_res["exit_code"], 1)
            self.assertTrue(fail_res["repair_plan"]["needs_repair"])
            self.assertEqual(fail_res["repair_plan"]["actions"][0]["operation"], "uniform_scale")

    def test_audit_and_plan_missing_asset_returns_unable(self) -> None:
        res = audit_and_plan("missing-12345.glb", "missing-contract.json")
        self.assertEqual(res["status"], "unable")
        self.assertEqual(res["exit_code"], 2)
        self.assertIsNone(res["repair_plan"])

    def test_glstage_render_diff_missing_dirs_returns_unable(self) -> None:
        res = render_diff("no-such-before-dir", "no-such-after-dir")
        self.assertEqual(res["status"], "unable")
        self.assertEqual(res["exit_code"], 2)
        self.assertEqual(res["errors"][0]["code"], "E_INPUT")

    def test_glstage_render_diff_with_mock_cli_returns_diff_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory(prefix="shipgate-mcp-diff-mock-") as tmp:
            folder = Path(tmp)
            before_dir = folder / "before"
            after_dir = folder / "after"
            before_dir.mkdir()
            after_dir.mkdir()

            stub = folder / "fake_glstage_diff.py"
            stub.write_text(
                "import json, sys\n"
                "from pathlib import Path\n"
                "out = Path(sys.argv[sys.argv.index('--out') + 1])\n"
                "out.mkdir(parents=True, exist_ok=True)\n"
                "diff = {'changed_views': 0, 'verdict': 'unchanged'}\n"
                "(out / 'diff.json').write_text(json.dumps(diff), encoding='utf-8')\n"
                "(out / 'pr-comment.md').write_text('## glstage-diff\\nAll 7 views unchanged.\\n', encoding='utf-8')\n"
                "print(json.dumps({'status': 'pass', 'exitCode': 0, 'diff': diff}))\n",
                encoding="utf-8",
            )

            res = render_diff(
                str(before_dir),
                str(after_dir),
                glstage_diff_cmd=[sys.executable, "-B", str(stub)],
            )
            self.assertEqual(res["status"], "pass")
            self.assertEqual(res["exit_code"], 0)
            self.assertEqual(res["diff"]["verdict"], "unchanged")
            self.assertIn("All 7 views unchanged.", res["pr_comment_markdown"])


if __name__ == "__main__":
    unittest.main()
