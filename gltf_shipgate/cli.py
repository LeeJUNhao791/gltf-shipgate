"""CLI with deterministic reports and create-only output."""

import argparse
from pathlib import Path

from . import __version__
from .adapter import inspect_asset, safe_path
from .contract import evaluate, load_contract
from .errors import GateError
from .report import base_report, render_json, render_markdown, render_svg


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
    report = base_report()
    out = None
    try:
        args = parser.parse_args(argv)
        if args.out is not None:
            out = safe_path(args.out)
            if out.exists():
                raise GateError("E_OUTPUT_EXISTS")
            if not out.parent.is_dir():
                raise GateError("E_OUTPUT_IO")
        policy, contract_hash = load_contract(args.contract)
        digest, measurements = inspect_asset(Path(args.asset))
        checks = evaluate(measurements, policy)
        failed = any(c["status"] == "fail" for c in checks)
        report.update(status="fail" if failed else "pass", exit_code=1 if failed else 0,
                      asset_sha256=digest, contract_sha256=contract_hash, contract=policy,
                      measurements=measurements, checks=checks)
    except GateError as exc:
        report["errors"] = [{"code": exc.code, "message": str(exc)}]
        if exc.code.startswith("E_OUTPUT") or exc.code == "E_ARGUMENT":
            out = None
    except (OSError, ValueError, OverflowError) as exc:
        error = GateError("E_ASSET")
        report["errors"] = [{"code": error.code, "message": str(error)}]
    if out is not None:
        try:
            content = {"report.json": render_json(report), "report.md": render_markdown(report),
                       "report-card.svg": render_svg(report)}
            out.mkdir()
            for name, value in content.items():
                with (out / name).open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(value)
        except OSError as exc:
            error = GateError("E_OUTPUT_EXISTS" if isinstance(exc, FileExistsError) else "E_OUTPUT_IO")
            report = base_report()
            report["errors"] = [{"code": error.code, "message": str(error)}]
    print(render_json(report), end="")
    return report["exit_code"]
