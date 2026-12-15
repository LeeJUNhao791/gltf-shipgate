"""Strictly read-only stdio JSON-RPC 2.0 MCP server (`shipgate-mcp`).

Exposes:
  1. `shipgate_audit_and_plan`: deterministic GLB contract audit + `--repair-plan`
     without modifying input assets or contracts.
  2. `glstage_render_diff`: invokes `glstage-diff` against two local glstage report
     directories in an isolated temporary output directory and returns structured
     7-view visual diff JSON + Markdown summary.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import __version__
from .adapter import inspect_asset, safe_path
from .contract import evaluate, load_contract
from .errors import GateError
from .repair_plan import build_repair_plan
from .report import apply_report_limitations, base_report

PROTOCOL_VERSION = "2024-11-05"
_DEFAULT_DIFF_TIMEOUT = 30

TOOLS: list[dict[str, Any]] = [
    {
        "name": "shipgate_audit_and_plan",
        "description": (
            "Read-only static GLB inspection against an explicit contract. "
            "Returns dimensions, grounding, placement, resource budget checks, "
            "optional WebGPU/TSL readiness checks (KTX2/WebP texture compression, "
            "Meshopt/Draco geometry compression, PBR validity, duplicate materials, "
            "empty nodes and hierarchy depth), input SHA-256 hashes, and an optional "
            "deterministic repair_plan for AI 3D agents."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "asset_path": {
                    "type": "string",
                    "description": "Local path to a .glb asset (symlinks refused).",
                },
                "contract_path": {
                    "type": "string",
                    "description": "Local path to an explicit shipgate JSON contract.",
                },
                "include_repair_plan": {
                    "type": "boolean",
                    "default": True,
                    "description": "Include deterministic numeric repair_plan when checks fail.",
                },
            },
            "required": ["asset_path", "contract_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "glstage_render_diff",
        "description": (
            "Compare two local glstage 7-view report directories offline via `glstage-diff` "
            "and return structured diff JSON and PR-comment Markdown without modifying inputs."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "before_report_dir": {
                    "type": "string",
                    "description": "Local directory containing the baseline glstage report.json.",
                },
                "after_report_dir": {
                    "type": "string",
                    "description": "Local directory containing the candidate glstage report.json.",
                },
            },
            "required": ["before_report_dir", "after_report_dir"],
            "additionalProperties": False,
        },
    },
]


def audit_and_plan(
    asset_path: str,
    contract_path: str,
    *,
    include_repair_plan: bool = True,
) -> dict[str, Any]:
    """Run read-only GLB contract check and optional repair plan in memory."""
    report = base_report()
    try:
        policy, contract_hash = load_contract(contract_path)
        digest, measurements = inspect_asset(Path(asset_path), webgpu_readiness="webgpu_readiness" in policy)
        checks = evaluate(measurements, policy)
        failed = any(c["status"] == "fail" for c in checks)
        report.update(
            status="fail" if failed else "pass",
            exit_code=1 if failed else 0,
            asset_sha256=digest,
            contract_sha256=contract_hash,
            contract=policy,
            measurements=measurements,
            checks=checks,
        )
        apply_report_limitations(report)
        if include_repair_plan:
            report["repair_plan"] = build_repair_plan(measurements, policy, checks)
    except GateError as exc:
        report["errors"] = [{"code": exc.code, "message": str(exc)}]
        if include_repair_plan:
            report["repair_plan"] = None
    except (OSError, ValueError, OverflowError):
        error = GateError("E_ASSET")
        report["errors"] = [{"code": error.code, "message": str(error)}]
        if include_repair_plan:
            report["repair_plan"] = None
    return report


def _resolve_glstage_diff_command(override_cmd: list[str] | None = None) -> list[str] | None:
    if override_cmd:
        return list(override_cmd)
    env_bin = os.environ.get("GLSTAGE_DIFF_BIN")
    if env_bin:
        return [env_bin]
    which_bin = shutil.which("glstage-diff")
    if which_bin:
        return [which_bin]
    node_bin = shutil.which("node")
    sibling_script = Path(__file__).resolve().parents[2] / "glstage" / "bin" / "glstage-diff.js"
    if node_bin and sibling_script.is_file():
        return [node_bin, str(sibling_script)]
    return None


def render_diff(
    before_report_dir: str,
    after_report_dir: str,
    *,
    glstage_diff_cmd: list[str] | None = None,
    timeout: int = _DEFAULT_DIFF_TIMEOUT,
) -> dict[str, Any]:
    """Compare two local glstage report directories using glstage-diff in an isolated temp dir."""
    try:
        before_safe = safe_path(before_report_dir)
        after_safe = safe_path(after_report_dir)
    except GateError as exc:
        return {
            "schema_version": 1,
            "tool": {"name": "shipgate-mcp", "version": __version__},
            "status": "unable",
            "exit_code": 2,
            "errors": [{"code": exc.code, "message": str(exc)}],
        }

    if not before_safe.is_dir() or not after_safe.is_dir():
        return {
            "schema_version": 1,
            "tool": {"name": "shipgate-mcp", "version": __version__},
            "status": "unable",
            "exit_code": 2,
            "errors": [{"code": "E_INPUT", "message": "Both before_report_dir and after_report_dir must be existing local directories."}],
        }

    cmd_prefix = _resolve_glstage_diff_command(glstage_diff_cmd)
    if cmd_prefix is None:
        return {
            "schema_version": 1,
            "tool": {"name": "shipgate-mcp", "version": __version__},
            "status": "unable",
            "exit_code": 2,
            "errors": [
                {
                    "code": "E_GLSTAGE_MISSING",
                    "message": "glstage-diff CLI not found on PATH, GLSTAGE_DIFF_BIN, or sibling ../glstage/bin/glstage-diff.js.",
                }
            ],
        }

    with tempfile.TemporaryDirectory(prefix="shipgate-mcp-diff-") as tmp_root:
        out_dir = Path(tmp_root) / "diff-out"
        try:
            proc = subprocess.run(
                [*cmd_prefix, str(before_safe), str(after_safe), "--out", str(out_dir)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {
                "schema_version": 1,
                "tool": {"name": "shipgate-mcp", "version": __version__},
                "status": "unable",
                "exit_code": 2,
                "errors": [{"code": "E_GLSTAGE_EXEC", "message": f"Failed to execute glstage-diff: {exc}"}],
            }

        try:
            cli_payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
        except json.JSONDecodeError:
            cli_payload = {}

        if proc.returncode != 0 or cli_payload.get("status") != "pass":
            return {
                "schema_version": 1,
                "tool": {"name": "shipgate-mcp", "version": __version__},
                "status": "unable",
                "exit_code": 2,
                "errors": cli_payload.get("errors")
                or [{"code": "E_GLSTAGE_DIFF", "message": f"glstage-diff exited with code {proc.returncode}"}],
            }

        diff_json_path = out_dir / "diff.json"
        pr_md_path = out_dir / "pr-comment.md"
        diff_data = json.loads(diff_json_path.read_text(encoding="utf-8")) if diff_json_path.is_file() else cli_payload.get("diff")
        pr_markdown = pr_md_path.read_text(encoding="utf-8") if pr_md_path.is_file() else ""

        return {
            "schema_version": 1,
            "tool": {"name": "shipgate-mcp", "version": __version__},
            "status": "pass",
            "exit_code": 0,
            "diff": diff_data,
            "pr_comment_markdown": pr_markdown,
            "errors": [],
        }


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_request(message: dict[str, Any]) -> dict[str, Any] | None:
    """Handle a single JSON-RPC 2.0 request."""
    method = message.get("method")
    req_id = message.get("id")
    params = message.get("params") or {}

    if not isinstance(method, str):
        return _jsonrpc_error(req_id, -32600, "Invalid Request: missing method")

    if req_id is None and method.startswith("notifications/"):
        return None

    if method == "initialize":
        client_ver = params.get("protocolVersion") if isinstance(params, dict) else None
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": client_ver if isinstance(client_ver, str) else PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "shipgate-mcp", "version": __version__},
            },
        )

    if method == "ping":
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": TOOLS})

    if method == "tools/call":
        if not isinstance(params, dict):
            return _jsonrpc_error(req_id, -32602, "Invalid params")
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return _jsonrpc_error(req_id, -32602, "arguments must be an object")

        if name == "shipgate_audit_and_plan":
            asset_path = arguments.get("asset_path")
            contract_path = arguments.get("contract_path")
            if not isinstance(asset_path, str) or not isinstance(contract_path, str):
                return _jsonrpc_result(
                    req_id,
                    {
                        "isError": True,
                        "content": [{"type": "text", "text": json.dumps({"status": "unable", "error": "asset_path and contract_path must be strings"})}],
                    },
                )
            include_plan = bool(arguments.get("include_repair_plan", True))
            payload = audit_and_plan(asset_path, contract_path, include_repair_plan=include_plan)
            return _jsonrpc_result(
                req_id,
                {
                    "isError": False,
                    "structuredContent": payload,
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
                },
            )

        if name == "glstage_render_diff":
            before_dir = arguments.get("before_report_dir")
            after_dir = arguments.get("after_report_dir")
            if not isinstance(before_dir, str) or not isinstance(after_dir, str):
                return _jsonrpc_result(
                    req_id,
                    {
                        "isError": True,
                        "content": [{"type": "text", "text": json.dumps({"status": "unable", "error": "before_report_dir and after_report_dir must be strings"})}],
                    },
                )
            payload = render_diff(before_dir, after_dir)
            return _jsonrpc_result(
                req_id,
                {
                    "isError": False,
                    "structuredContent": payload,
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
                },
            )

        return _jsonrpc_error(req_id, -32602, f"Unknown tool: {name}")

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


def main() -> int:
    """Line-delimited JSON-RPC 2.0 stdio server loop."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = _jsonrpc_error(None, -32700, f"Parse error: {exc}")
        else:
            if not isinstance(req, dict):
                resp = _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")
            else:
                resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
