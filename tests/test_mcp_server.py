"""Stdio MCP contract tests for `shipgate-mcp` (`gltf_shipgate.mcp_server`)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gltf_shipgate.mcp_server import audit_and_plan, render_diff
from tests.fixtures import contract, webgpu_contract, write_bloated_ai_glb, write_glb, write_optimized_webgpu_glb

ROOT = Path(__file__).resolve().parents[1]
SIBLING_GLSTAGE_DIFF = ROOT.parent / "glstage" / "bin" / "glstage-diff.js"
NODE_BIN = shutil.which("node")
STANDARD_VIEWS = ("front", "back", "left", "right", "top", "bottom", "isometric")


def _write_minimal_glstage_report_dir(
    report_dir: Path,
    *,
    asset_tag: str,
    view_overrides: dict[str, tuple[str, dict[str, float]]] | None = None,
) -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    views_dir = report_dir / "views"
    views_dir.mkdir(parents=True, exist_ok=True)
    overrides = view_overrides or {}
    views = []
    for name in STANDARD_VIEWS:
        tag, pixel_stats = overrides.get(
            name,
            (f"{asset_tag}-{name}", {"foregroundFraction": 0.25, "darkFraction": 0.1}),
        )
        png_bytes = b"\x89PNG\r\n\x1a\n" + tag.encode("utf-8")
        rel_file = f"views/{name}.png"
        (report_dir / rel_file).write_bytes(png_bytes)
        views.append(
            {
                "name": name,
                "file": rel_file,
                "sha256": hashlib.sha256(png_bytes).hexdigest(),
                "pixelStats": pixel_stats,
            }
        )

    asset_sha = hashlib.sha256(asset_tag.encode("utf-8")).hexdigest()
    report = {
        "schemaVersion": 1,
        "tool": {"name": "glstage", "version": "0.1.0-preview.2"},
        "status": "pass",
        "exitCode": 0,
        "environment": {
            "node": "v22.14.0",
            "platform": "win32",
            "arch": "x64",
            "osRelease": "test",
            "playwright": "1.65.2",
            "three": "0.187.0",
            "browserVersion": "159.0.8154.6",
            "browserRevision": "1255",
            "browserExecutable": "/synthetic/chromium",
            "browserCommandLine": ["/synthetic/chromium", "--headless"],
            "browserSha256": "a" * 64,
            "renderer": "SwiftShader",
            "vendor": "Google Inc.",
            "webgl": "WebGL 2.0",
            "softwareRenderer": True,
        },
        "settings": {
            "width": 640,
            "height": 640,
            "deviceScaleFactor": 1,
            "background": "#eeeeee",
            "cameraFov": 45,
            "framingMargin": 1.25,
            "pose": "initial",
            "lights": {"hemisphere": 2, "key": 3, "fill": 1.5},
            "chromiumArgs": [
                "--enable-automation",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
            ],
        },
        "input": {
            "path": str(report_dir / "model.glb"),
            "bytes": 1024,
            "sha256Before": asset_sha,
            "sha256After": asset_sha,
            "unchanged": True,
        },
        "decoders": {
            "draco": {"kind": "mesh", "status": "not-used", "attempted": 0, "succeeded": 0, "errors": []},
            "ktx2": {"kind": "texture", "status": "not-used", "attempted": 0, "succeeded": 0, "errors": []},
        },
        "errors": [],
        "warnings": [],
        "views": views,
    }
    (report_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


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

    @unittest.skipUnless(
        NODE_BIN is not None and SIBLING_GLSTAGE_DIFF.is_file(),
        "Requires node and sibling glstage/bin/glstage-diff.js",
    )
    def test_glstage_render_diff_real_sibling_cli(self) -> None:
        assert NODE_BIN is not None
        with tempfile.TemporaryDirectory(prefix="shipgate-mcp-diff-real-") as tmp:
            folder = Path(tmp)
            before_dir = folder / "before"
            after_dir = folder / "after"

            _write_minimal_glstage_report_dir(before_dir, asset_tag="asset-v1")
            after_overrides = {
                name: (f"asset-v1-{name}", {"foregroundFraction": 0.25, "darkFraction": 0.1})
                for name in STANDARD_VIEWS
            }
            after_overrides["front"] = (
                "asset-v2-front-fixed",
                {"foregroundFraction": 0.4, "darkFraction": 0.05},
            )
            _write_minimal_glstage_report_dir(
                after_dir,
                asset_tag="asset-v2",
                view_overrides=after_overrides,
            )

            before_raw = (before_dir / "report.json").read_bytes()
            after_raw = (after_dir / "report.json").read_bytes()

            res = render_diff(
                str(before_dir),
                str(after_dir),
                glstage_diff_cmd=[NODE_BIN, str(SIBLING_GLSTAGE_DIFF)],
            )

            self.assertEqual(res["status"], "pass", msg=res.get("errors"))
            self.assertEqual(res["exit_code"], 0)
            self.assertEqual(res["errors"], [])

            diff = res["diff"]
            self.assertIsInstance(diff, dict)
            self.assertEqual(diff["schemaVersion"], 1)
            self.assertEqual(diff["tool"], "glstage-diff")
            self.assertEqual(diff["status"]["transition"], "pass -> pass")
            self.assertTrue(diff["asset"]["changed"])
            self.assertEqual(diff["summary"]["changedViews"], 1)
            self.assertEqual(diff["summary"]["unchangedViews"], 6)
            self.assertEqual(len(diff["views"]), 7)

            front = next(view for view in diff["views"] if view["name"] == "front")
            self.assertEqual(front["status"], "changed")
            self.assertEqual(front["pixelStatsDelta"]["foregroundFractionDelta"], 0.15)
            self.assertEqual(front["pixelStatsDelta"]["darkFractionDelta"], -0.05)

            pr_md = res["pr_comment_markdown"]
            self.assertIsInstance(pr_md, str)
            self.assertTrue(pr_md.strip())
            self.assertIn("## glstage 7-View Comparison", pr_md)
            self.assertIn("Summary: 1 changed, 6 unchanged, 0 added, 0 removed, 0 missing.", pr_md)

            self.assertEqual((before_dir / "report.json").read_bytes(), before_raw)
            self.assertEqual((after_dir / "report.json").read_bytes(), after_raw)

    def test_stdio_webgpu_readiness_audit_and_plan_fail_and_pass(self) -> None:
        with tempfile.TemporaryDirectory(prefix="shipgate-mcp-webgpu-") as tmp:
            folder = Path(tmp)
            bloated = folder / "bloated.glb"
            optimized = folder / "optimized.glb"
            write_bloated_ai_glb(bloated, empty_nodes=22, duplicate_materials=3, png_size=512)
            write_optimized_webgpu_glb(optimized, ktx2_size=512)
            contract_path = folder / "webgpu.contract.json"
            contract_path.write_text(json.dumps(webgpu_contract()), encoding="utf-8")

            bloated_before = bloated.read_bytes()
            optimized_before = optimized.read_bytes()

            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "shipgate_audit_and_plan",
                        "arguments": {"asset_path": str(bloated), "contract_path": str(contract_path)},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "shipgate_audit_and_plan",
                        "arguments": {"asset_path": str(optimized), "contract_path": str(contract_path)},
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
            self.assertEqual(bloated.read_bytes(), bloated_before)
            self.assertEqual(optimized.read_bytes(), optimized_before)

            responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(len(responses), 3)
            self.assertEqual(responses[0]["result"]["serverInfo"]["version"], "0.2.0")

            fail_res = responses[1]["result"]["structuredContent"]
            self.assertEqual(fail_res["status"], "fail")
            self.assertEqual(fail_res["exit_code"], 1)
            self.assertIn("webgpu_readiness", fail_res["measurements"])
            self.assertEqual(
                [a["operation"] for a in fail_res["repair_plan"]["actions"]],
                ["compress_ktx2", "compress_meshopt", "dedupe_materials", "flatten_empty_nodes"],
            )

            pass_res = responses[2]["result"]["structuredContent"]
            self.assertEqual(pass_res["status"], "pass")
            self.assertEqual(pass_res["exit_code"], 0)
            self.assertEqual(pass_res["repair_plan"], {"schema_version": "1.0", "needs_repair": False, "actions": []})


if __name__ == "__main__":
    unittest.main()
