"""CLI with deterministic reports and create-only output."""

import argparse
from pathlib import Path

from . import __version__
from .adapter import inspect_asset, safe_path
from .contract import evaluate, load_contract
from .errors import GateError
from .repair_plan import build_repair_plan
from .report import apply_report_limitations, base_report, render_json, render_markdown, render_svg


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise GateError("E_ARGUMENT")


def main(argv=None):
    parser = Parser(prog="gltf-shipgate", description="Static GLB checks against an explicit asset contract.")
    parser.add_argument("--version", action="version", version="gltf-shipgate " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check")
    check.add_argument("asset")
    check.add_argument("--contract", required=True)
    check.add_argument("--out", help="Create a new report directory; existing paths are refused.")
    check.add_argument("--repair-plan", action="store_true",
                       help="Emit a deterministic repair_plan for failed checks without modifying the asset.")
    report = base_report()
    out = None
    include_repair_plan = False
    try:
        args = parser.parse_args(argv)
        include_repair_plan = bool(args.repair_plan)
        if args.out is not None:
            out = safe_path(args.out)
            if out.exists():
                raise GateError("E_OUTPUT_EXISTS")
            if not out.parent.is_dir():
                raise GateError("E_OUTPUT_IO")
        policy, contract_hash = load_contract(args.contract)
        digest, measurements = inspect_asset(Path(args.asset), webgpu_readiness="webgpu_readiness" in policy)
        checks = evaluate(measurements, policy)
        failed = any(c["status"] == "fail" for c in checks)
        report.update(status="fail" if failed else "pass", exit_code=1 if failed else 0,
                      asset_sha256=digest, contract_sha256=contract_hash, contract=policy,
                      measurements=measurements, checks=checks)
        apply_report_limitations(report)
        if include_repair_plan:
            report["repair_plan"] = build_repair_plan(measurements, policy, checks)
    except GateError as exc:
        report["errors"] = [{"code": exc.code, "message": str(exc)}]
        if include_repair_plan:
            report["repair_plan"] = None
        if exc.code.startswith("E_OUTPUT") or exc.code == "E_ARGUMENT":
            out = None
    except (OSError, ValueError, OverflowError) as exc:
        error = GateError("E_ASSET")
        report["errors"] = [{"code": error.code, "message": str(error)}]
        if include_repair_plan:
            report["repair_plan"] = None
    if out is not None:
        try:
            content = {"report.json": render_json(report), "report.md": render_markdown(report),
                       "report-card.svg": render_svg(report)}
            if include_repair_plan and report.get("repair_plan") is not None:
                content["repair-plan.json"] = render_json(report["repair_plan"])
            out.mkdir()
            for name, value in content.items():
                with (out / name).open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(value)
        except OSError as exc:
            error = GateError("E_OUTPUT_EXISTS" if isinstance(exc, FileExistsError) else "E_OUTPUT_IO")
            report = base_report()
            if include_repair_plan:
                report["repair_plan"] = None
            report["errors"] = [{"code": error.code, "message": str(error)}]
    print(render_json(report), end="")
    return report["exit_code"]
