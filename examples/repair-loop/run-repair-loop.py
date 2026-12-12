#!/usr/bin/env python3
"""End-to-end offline repair-loop demo using gltf-shipgate --repair-plan.

Demonstrates the closed loop for a 3D asset CI gate or AI coding agent:
  1. Run `gltf-shipgate check <before.glb> --contract <contract.json> --repair-plan --out <before-static>`
     on a synthetic scaled + floating + off-center GLB (fails with exit 1 and emits repair-plan.json).
  2. Apply the deterministic scene-root repair transform from repair-plan.json into a new <after.glb>
     without mutating <before.glb>.
  3. Re-run `gltf-shipgate check <after.glb> --contract <contract.json> --repair-plan --out <after-static>`
     and verify exit 0 with needs_repair=False.
  4. Emit the exact `glstage` + `glstage-diff` commands (for glstage >= 0.1.0-preview.2) to render
     7-view previews and produce diff.json + pr-comment.md for GitHub PR reviews.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[2]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _encode_glb(doc: dict, bin_payload: bytes) -> bytes:
    json_bytes = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode("utf-8")
    json_bytes += b" " * (-len(json_bytes) % 4)
    padded_bin = bin_payload + b"\0" * (-len(bin_payload) % 4)
    total_length = 12 + 8 + len(json_bytes) + 8 + len(padded_bin)
    return (
        struct.pack("<4sII", b"glTF", 2, total_length)
        + struct.pack("<I4s", len(json_bytes), b"JSON")
        + json_bytes
        + struct.pack("<I4s", len(padded_bin), b"BIN\0")
        + padded_bin
    )


def _decode_glb(raw: bytes) -> tuple[dict, bytes]:
    if len(raw) < 20:
        raise ValueError("GLB too short")
    magic, version, length = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF" or version != 2 or length != len(raw):
        raise ValueError("Invalid GLB header")
    json_len, json_type = struct.unpack_from("<I4s", raw, 12)
    if json_type != b"JSON" or 20 + json_len > length:
        raise ValueError("Invalid GLB JSON chunk")
    doc = json.loads(raw[20 : 20 + json_len].decode("utf-8"))
    offset = 20 + json_len
    bin_payload = b""
    if offset < length:
        bin_len, bin_type = struct.unpack_from("<I4s", raw, offset)
        if bin_type != b"BIN\0" or offset + 8 + bin_len > length:
            raise ValueError("Invalid GLB BIN chunk")
        bin_payload = raw[offset + 8 : offset + 8 + bin_len]
    return doc, bin_payload


def build_synthetic_broken_glb(dest: Path) -> None:
    """Create a synthetic 1x2x3 m box exported at 2x scale, floating +0.5 m, and shifted in XZ."""
    points = [
        (-0.5, 0.0, -1.5), (0.5, 0.0, -1.5), (0.5, 2.0, -1.5), (-0.5, 2.0, -1.5),
        (-0.5, 0.0, 1.5), (0.5, 0.0, 1.5), (0.5, 2.0, 1.5), (-0.5, 2.0, 1.5),
    ]
    indices = [
        0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4,
        3, 7, 6, 3, 6, 2, 0, 4, 7, 0, 7, 3, 1, 2, 6, 1, 6, 5,
    ]
    data = struct.pack("<24f", *(v for p in points for v in p)) + struct.pack("<36H", *indices)
    doc = {
        "asset": {"version": "2.0", "generator": "gltf-shipgate repair-loop synthetic demo"},
        "buffers": [{"byteLength": len(data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": 96},
            {"buffer": 0, "byteOffset": 96, "byteLength": 72},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 8,
                "type": "VEC3",
                "min": [-0.5, 0.0, -1.5],
                "max": [0.5, 2.0, 1.5],
            },
            {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        # Intentionally 2x oversized, floating +0.5 m on Y, and shifted on X/Z
        "nodes": [{"mesh": 0, "scale": [2.0, 2.0, 2.0], "translation": [1.0, 0.5, -0.5]}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    with dest.open("xb") as stream:
        stream.write(_encode_glb(doc, data))


def build_box_contract() -> dict:
    return {
        "schema_version": 1,
        "dimensions_m": {"expected": [1, 2, 3], "tolerance": 1e-06},
        "ground_min_y_m": {"min": -1e-06, "max": 1e-06},
        "origin_to_center_m": {
            "min": [-1e-06, 0.999999, -1e-06],
            "max": [1e-06, 1.000001, 1e-06],
        },
        "budgets": {
            "max_triangles": 12,
            "max_draw_calls": 1,
            "max_texture_dimension": 8,
            "max_texture_vram_bytes": 171,
            "max_file_bytes": 100000,
        },
    }


def apply_scene_root_repair(src_glb: Path, dst_glb: Path, repair_plan: dict) -> dict:
    """Apply deterministic scene-root scale/translation actions into a new GLB file."""
    doc, bin_payload = _decode_glb(src_glb.read_bytes())
    scale = [1.0, 1.0, 1.0]
    translation = [0.0, 0.0, 0.0]
    applied_operations = []
    skipped_operations = []

    for action in repair_plan.get("actions", []):
        op = action.get("operation")
        params = action.get("parameters", {})
        if op == "uniform_scale":
            factor = float(params["scale_factor"])
            scale = [s * factor for s in scale]
            applied_operations.append(op)
        elif op == "non_uniform_scale":
            scale = [
                scale[0] * float(params["scale_x"]),
                scale[1] * float(params["scale_y"]),
                scale[2] * float(params["scale_z"]),
            ]
            applied_operations.append(op)
        elif op == "translate_y":
            translation[1] += float(params["delta_y"])
            applied_operations.append(op)
        elif op == "translate_xz":
            translation[0] += float(params["delta_x"])
            translation[2] += float(params["delta_z"])
            applied_operations.append(op)
        else:
            skipped_operations.append(op)

    scenes = doc.get("scenes", [])
    scene_index = doc.get("scene", 0)
    if not scenes or not (0 <= scene_index < len(scenes)):
        raise ValueError("GLB has no active scene to wrap")
    nodes = doc.setdefault("nodes", [])
    active_roots = list(scenes[scene_index].get("nodes", []))
    if not active_roots:
        raise ValueError("Active scene has no root nodes")

    repair_node: dict = {"name": "shipgate_repair_root", "children": active_roots}
    if scale != [1.0, 1.0, 1.0]:
        repair_node["scale"] = scale
    if translation != [0.0, 0.0, 0.0]:
        repair_node["translation"] = translation

    new_root_index = len(nodes)
    nodes.append(repair_node)
    # Replace active_roots in any scene that referenced them so the node forest stays valid.
    active_root_set = set(active_roots)
    for scene in scenes:
        scene_nodes = scene.get("nodes", [])
        if any(idx in active_root_set for idx in scene_nodes):
            remaining = [idx for idx in scene_nodes if idx not in active_root_set]
            scene["nodes"] = [new_root_index, *remaining]

    with dst_glb.open("xb") as stream:
        stream.write(_encode_glb(doc, bin_payload))

    return {
        "applied_operations": applied_operations,
        "skipped_operations": skipped_operations,
        "scale": scale,
        "translation": translation,
    }


def _run_shipgate_check(asset: Path, contract_path: Path, out_dir: Path) -> tuple[int, dict]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    existing_pythonpath = env.get("PYTHONPATH", "")
    repo_str = str(REPO_ROOT)
    if repo_str not in existing_pythonpath.split(os.pathsep):
        env["PYTHONPATH"] = f"{repo_str}{os.pathsep}{existing_pythonpath}" if existing_pythonpath else repo_str

    proc = subprocess.run(
        [
            sys.executable, "-B", "-m", "gltf_shipgate", "check",
            str(asset),
            "--contract", str(contract_path),
            "--repair-plan",
            "--out", str(out_dir),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        env=env,
    )
    if proc.stderr:
        raise RuntimeError(f"gltf-shipgate wrote to stderr: {proc.stderr}")
    report = json.loads(proc.stdout)
    return proc.returncode, report


def run_repair_loop(out_dir: Path) -> dict:
    """Execute the full offline static check -> repair-plan -> transform -> re-check loop."""
    out_dir = Path(out_dir).resolve()
    if out_dir.exists():
        raise FileExistsError(f"Output directory already exists: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=False)

    before_glb = out_dir / "before.glb"
    after_glb = out_dir / "after.glb"
    contract_path = out_dir / "contract.json"
    before_static = out_dir / "before-static"
    after_static = out_dir / "after-static"

    build_synthetic_broken_glb(before_glb)
    before_sha_initial = _sha256(before_glb)
    with contract_path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(build_box_contract(), indent=2) + "\n")

    # Step 1: Initial static gate with --repair-plan (expected exit 1)
    before_exit, before_report = _run_shipgate_check(before_glb, contract_path, before_static)
    if before_exit != 1:
        raise RuntimeError(f"Expected initial gate to fail with exit 1, got {before_exit}")
    before_plan_path = before_static / "repair-plan.json"
    before_plan = json.loads(before_plan_path.read_text(encoding="utf-8"))
    if not before_plan.get("needs_repair"):
        raise RuntimeError("Expected repair-plan.json to report needs_repair=True")

    # Step 2: Apply deterministic scene-root repair into a new GLB
    applied = apply_scene_root_repair(before_glb, after_glb, before_plan)
    before_sha_after = _sha256(before_glb)
    if before_sha_after != before_sha_initial:
        raise RuntimeError("Input before.glb was unexpectedly modified")
    after_sha = _sha256(after_glb)

    # Step 3: Re-run static gate on repaired asset (expected exit 0)
    after_exit, after_report = _run_shipgate_check(after_glb, contract_path, after_static)
    if after_exit != 0:
        raise RuntimeError(f"Expected repaired asset to pass with exit 0, got {after_exit}")
    after_plan_path = after_static / "repair-plan.json"
    after_plan = json.loads(after_plan_path.read_text(encoding="utf-8"))
    if after_plan.get("needs_repair") or after_plan.get("actions"):
        raise RuntimeError("Expected repaired asset repair-plan.json to have needs_repair=False and empty actions")

    # Step 4: Emit exact glstage + glstage-diff commands (requires glstage >= 0.1.0-preview.2)
    glstage_commands = [
        f"glstage {before_glb} --out {out_dir / 'before-render'}",
        f"glstage {after_glb} --out {out_dir / 'after-render'}",
        f"glstage-diff {out_dir / 'before-render'} {out_dir / 'after-render'} --out {out_dir / 'diff-out'}",
    ]

    summary = {
        "schema_version": "1.0",
        "before_glb": str(before_glb),
        "before_sha256": before_sha_initial,
        "before_unchanged": before_sha_after == before_sha_initial,
        "after_glb": str(after_glb),
        "after_sha256": after_sha,
        "before_exit_code": before_exit,
        "after_exit_code": after_exit,
        "before_repair_plan": before_plan,
        "applied_transform": applied,
        "after_repair_plan": after_plan,
        "artifacts": {
            "before_repair_plan": str(before_plan_path),
            "after_repair_plan": str(after_plan_path),
        },
        "next_steps_glstage_diff": {
            "requires": "glstage >= 0.1.0-preview.2",
            "commands": glstage_commands,
            "outputs": ["diff.json", "pr-comment.md"],
        },
    }

    with (out_dir / "loop-summary.json").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(summary, indent=2) + "\n")

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the offline gltf-shipgate --repair-plan closed-loop demo.",
    )
    parser.add_argument(
        "--out",
        required=True,
        help="New output directory to create (refuses existing directories).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print only the JSON loop summary to stdout.",
    )
    args = parser.parse_args(argv)
    summary = run_repair_loop(Path(args.out))
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        ops = ", ".join(summary["applied_transform"]["applied_operations"])
        print(f"Step 1 (before): exit {summary['before_exit_code']} -> {summary['artifacts']['before_repair_plan']}")
        print(f"Step 2 (repair): applied [{ops}] -> {summary['after_glb']}")
        print(f"Step 3 (after):  exit {summary['after_exit_code']} -> {summary['artifacts']['after_repair_plan']}")
        print("Step 4 (optional 7-view visual diff, requires glstage >= 0.1.0-preview.2):")
        for cmd in summary["next_steps_glstage_diff"]["commands"]:
            print(f"  {cmd}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
