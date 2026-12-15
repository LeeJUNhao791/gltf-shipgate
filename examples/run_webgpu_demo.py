#!/usr/bin/env python3
"""Offline WebGPU / TSL & AI-3D readiness gate demo (stdlib only).

Creates two synthetic GLB 2.0 assets in a new output directory:
  1. bloated-ai-asset.glb: uncompressed 512x512 PNG, 22 nested empty wrapper nodes,
     3 redundant duplicate PBR materials, no geometry compression -> exit 1 FAIL +
     4-action deterministic repair_plan (compress_ktx2, compress_meshopt,
     dedupe_materials, flatten_empty_nodes).
  2. optimized-webgpu-asset.glb: 512x512 KTX2 BasisLZ texture (KHR_texture_basisu),
     EXT_meshopt_compression declared, 1 deduplicated PBR material, flat 1-node
     hierarchy -> exit 0 PASS (needs_repair: false).

Both input GLBs are verified byte-unchanged before and after inspection.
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
import zlib


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTRACT = REPO_ROOT / "examples" / "webgpu-ready.contract.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_png(width: int = 512, height: int = 512) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    row = b"\x00" + bytes([96, 148, 210, 255]) * width
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * height, level=9))
        + chunk(b"IEND", b"")
    )


def _build_ktx2(width: int = 512, height: int = 512, supercompression: int = 1) -> bytes:
    return (
        b"\xabKTX 20\xbb\r\n\x1a\n"
        + struct.pack("<9I", 0, 1, width, height, 0, 0, 1, 1, supercompression)
        + b"\x00" * 32
    )


def _base_box() -> tuple[dict, bytes]:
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
        "asset": {"version": "2.0", "generator": "gltf-shipgate v0.2.0 webgpu demo"},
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
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    return doc, data


def _encode_glb(doc: dict, data: bytes) -> bytes:
    json_bytes = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode("utf-8")
    json_bytes += b" " * (-len(json_bytes) % 4)
    bin_bytes = data + b"\0" * (-len(data) % 4)
    total = 28 + len(json_bytes) + len(bin_bytes)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(json_bytes), b"JSON") + json_bytes
        + struct.pack("<I4s", len(bin_bytes), b"BIN\0") + bin_bytes
    )


def write_demo_glbs(out_dir: Path) -> tuple[Path, Path]:
    bloated_path = out_dir / "bloated-ai-asset.glb"
    optimized_path = out_dir / "optimized-webgpu-asset.glb"

    doc, data = _base_box()
    png_bytes = _build_png(512, 512)
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(png_bytes)})
    data += png_bytes
    doc["buffers"][0]["byteLength"] = len(data)
    doc["images"] = [{"bufferView": 2, "mimeType": "image/png"}]
    doc["textures"] = [{"source": 0}]
    doc["materials"] = [
        {
            "name": f"AI_Mat_{i}",
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "metallicFactor": 0.0,
                "roughnessFactor": 0.85,
                "baseColorTexture": {"index": 0},
            },
        }
        for i in range(4)
    ]
    nodes = [{"name": f"Wrapper_{i}", "children": [i + 1]} for i in range(22)]
    nodes.append({"name": "MeshLeaf", "mesh": 0})
    doc["nodes"] = nodes
    with bloated_path.open("xb") as stream:
        stream.write(_encode_glb(doc, data))

    opt_doc, opt_data = _base_box()
    ktx2_bytes = _build_ktx2(512, 512, supercompression=1)
    opt_doc["bufferViews"].append({"buffer": 0, "byteOffset": len(opt_data), "byteLength": len(ktx2_bytes)})
    opt_data += ktx2_bytes
    opt_doc["buffers"][0]["byteLength"] = len(opt_data)
    opt_doc["extensionsUsed"] = ["EXT_meshopt_compression", "KHR_texture_basisu"]
    opt_doc["images"] = [{"bufferView": 2, "mimeType": "image/ktx2"}]
    opt_doc["textures"] = [{"extensions": {"KHR_texture_basisu": {"source": 0}}}]
    opt_doc["materials"] = [
        {
            "name": "PBR_Clean",
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "metallicFactor": 0.0,
                "roughnessFactor": 0.85,
                "baseColorTexture": {"index": 0},
            },
        }
    ]
    with optimized_path.open("xb") as stream:
        stream.write(_encode_glb(opt_doc, opt_data))

    return bloated_path, optimized_path


def _run_check(asset: Path, contract_path: Path, report_dir: Path) -> tuple[int, dict]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    existing = env.get("PYTHONPATH", "")
    repo_str = str(REPO_ROOT)
    if repo_str not in existing.split(os.pathsep):
        env["PYTHONPATH"] = f"{repo_str}{os.pathsep}{existing}" if existing else repo_str
    proc = subprocess.run(
        [
            sys.executable, "-B", "-m", "gltf_shipgate", "check",
            str(asset), "--contract", str(contract_path),
            "--repair-plan", "--out", str(report_dir),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        env=env,
    )
    if proc.stderr:
        raise RuntimeError(f"gltf-shipgate wrote to stderr: {proc.stderr}")
    return proc.returncode, json.loads(proc.stdout)


def run_webgpu_demo(out_dir: Path, contract_path: Path = DEFAULT_CONTRACT) -> dict:
    out_dir = Path(out_dir).resolve()
    if out_dir.exists():
        raise FileExistsError(f"Output directory already exists: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=False)

    bloated_glb, optimized_glb = write_demo_glbs(out_dir)
    bloated_before = _sha256(bloated_glb)
    optimized_before = _sha256(optimized_glb)

    bloated_exit, bloated_report = _run_check(bloated_glb, contract_path, out_dir / "bloated-report")
    optimized_exit, optimized_report = _run_check(optimized_glb, contract_path, out_dir / "optimized-report")

    if bloated_exit != 1:
        raise RuntimeError(f"Expected bloated asset to fail with exit 1, got {bloated_exit}")
    if optimized_exit != 0:
        raise RuntimeError(f"Expected optimized asset to pass with exit 0, got {optimized_exit}")

    bloated_after = _sha256(bloated_glb)
    optimized_after = _sha256(optimized_glb)
    if bloated_before != bloated_after or optimized_before != optimized_after:
        raise RuntimeError("Input GLB bytes changed unexpectedly during static inspection")

    summary = {
        "schema_version": "1.0",
        "bloated": {
            "exit_code": bloated_exit,
            "status": bloated_report["status"],
            "sha256": bloated_before,
            "unchanged": True,
            "failed_checks": [c["id"] for c in bloated_report["checks"] if c["status"] == "fail"],
            "repair_operations": [a["operation"] for a in bloated_report["repair_plan"]["actions"]],
            "repair_plan": bloated_report["repair_plan"],
        },
        "optimized": {
            "exit_code": optimized_exit,
            "status": optimized_report["status"],
            "sha256": optimized_before,
            "unchanged": True,
            "failed_checks": [c["id"] for c in optimized_report["checks"] if c["status"] == "fail"],
            "repair_operations": [a["operation"] for a in optimized_report["repair_plan"]["actions"]],
            "repair_plan": optimized_report["repair_plan"],
        },
    }
    with (out_dir / "webgpu-demo-summary.json").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(summary, indent=2) + "\n")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run offline WebGPU/TSL readiness gate demo.")
    parser.add_argument("--out", required=True, help="New output directory to create (refuses existing paths).")
    parser.add_argument("--contract", default=str(DEFAULT_CONTRACT), help="Contract JSON path.")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary to stdout.")
    args = parser.parse_args(argv)

    summary = run_webgpu_demo(Path(args.out), Path(args.contract))
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        b = summary["bloated"]
        o = summary["optimized"]
        print(f"Bloated AI-like GLB : exit {b['exit_code']} ({b['status'].upper()}) -> actions: {', '.join(b['repair_operations'])}")
        print(f"Optimized WebGPU GLB: exit {o['exit_code']} ({o['status'].upper()}) -> needs_repair: {o['repair_plan']['needs_repair']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
