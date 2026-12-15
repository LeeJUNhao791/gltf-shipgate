"""Unit and CLI integration tests for opt-in WebGPU / TSL & AI-3D readiness checks (v0.2.0)."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from gltf_shipgate.webgpu import probe_image_header
from tests.fixtures import (
    contract,
    encode,
    jpeg,
    ktx2,
    model,
    png,
    webgpu_contract,
    webp_vp8,
    webp_vp8l,
    webp_vp8x,
    write_bloated_ai_glb,
    write_glb,
    write_optimized_webgpu_glb,
)


ROOT = Path(__file__).resolve().parents[1]
DEMO_SCRIPT = ROOT / "examples" / "run_webgpu_demo.py"


class WebGPUReadinessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix=".test-webgpu-", dir=ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.asset = self.folder / "PRIVATE_webgpu_asset.glb"
        self.contract_path = self.folder / "PRIVATE_webgpu_contract.json"
        self.policy = webgpu_contract()

    def run_gate(self, expected, policy=None, extra=(), timeout=15):
        self.contract_path.write_text(
            json.dumps(self.policy if policy is None else policy),
            encoding="utf-8",
        )
        before = self.asset.read_bytes()
        proc = subprocess.run(
            [
                sys.executable, "-B", "-m", "gltf_shipgate", "check",
                str(self.asset), "--contract", str(self.contract_path), *map(str, extra),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
        )
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(self.asset.read_bytes(), before)
        report = json.loads(proc.stdout)
        self.assertEqual(report["exit_code"], expected)
        self.assertEqual(report["status"], {0: "pass", 1: "fail", 2: "unable"}[expected])
        return report, proc.stdout

    def test_image_header_prober_supports_png_jpeg_webp_and_ktx2(self):
        cases = [
            (png(64, 32), "png", 64, 32, False),
            (jpeg(128, 96), "jpeg", 128, 96, False),
            (webp_vp8(64, 32), "webp", 64, 32, True),
            (webp_vp8l(48, 24), "webp", 48, 24, True),
            (webp_vp8x(256, 128), "webp", 256, 128, True),
            (ktx2(512, 256, supercompression=1), "ktx2", 512, 256, True),
            (ktx2(1024, 1024, supercompression=2), "ktx2", 1024, 1024, True),
        ]
        for raw, fmt, w, h, compressed in cases:
            with self.subTest(fmt=fmt, w=w, h=h):
                info = probe_image_header(raw)
                self.assertEqual(info["detected_format"], fmt)
                self.assertEqual(info["width"], w)
                self.assertEqual(info["height"], h)
                self.assertEqual(info["compressed_format"], compressed)

    def test_bloated_ai_glb_fails_with_four_deterministic_repair_actions(self):
        write_bloated_ai_glb(self.asset, empty_nodes=22, duplicate_materials=3, png_size=512)
        out_dir = self.folder / "bloated-out"
        report, stdout1 = self.run_gate(1, extra=("--repair-plan", "--out", out_dir))
        _, stdout2 = self.run_gate(1, extra=("--repair-plan",))
        self.assertEqual(stdout1, stdout2)

        wg = report["measurements"]["webgpu_readiness"]
        self.assertEqual(wg["textures"]["uncompressed_image_count"], 1)
        self.assertEqual(wg["textures"]["uncompressed_image_indices"], [0])
        self.assertEqual(wg["textures"]["max_texture_dimension_px"], 512)
        self.assertFalse(wg["geometry"]["has_geometry_compression"])
        self.assertTrue(wg["materials"]["pbr_materials_valid"])
        self.assertEqual(wg["materials"]["duplicate_material_count"], 3)
        self.assertEqual(wg["materials"]["duplicate_material_groups"], [[0, 1, 2, 3]])
        self.assertEqual(wg["scene_graph"]["total_nodes"], 23)
        self.assertEqual(wg["scene_graph"]["empty_node_count"], 22)
        self.assertEqual(wg["scene_graph"]["max_node_depth"], 23)

        failed_ids = [c["id"] for c in report["checks"] if c["status"] == "fail"]
        self.assertEqual(
            failed_ids,
            [
                "webgpu_readiness.require_texture_compression",
                "webgpu_readiness.require_geometry_compression",
                "webgpu_readiness.max_duplicate_materials",
                "webgpu_readiness.max_empty_nodes",
                "webgpu_readiness.max_empty_node_ratio",
                "webgpu_readiness.max_node_depth",
            ],
        )

        plan = report["repair_plan"]
        self.assertTrue(plan["needs_repair"])
        self.assertEqual(
            [a["operation"] for a in plan["actions"]],
            ["compress_ktx2", "compress_meshopt", "dedupe_materials", "flatten_empty_nodes"],
        )
        ops = {a["operation"]: a for a in plan["actions"]}
        self.assertIn("etc1s", " ".join(ops["compress_ktx2"]["parameters"]["recommended_commands"]))
        self.assertIn("uastc", " ".join(ops["compress_ktx2"]["parameters"]["recommended_commands"]))
        self.assertIn("meshopt", ops["compress_meshopt"]["parameters"]["recommended_command"])
        self.assertEqual(ops["dedupe_materials"]["parameters"]["duplicate_groups"], [[0, 1, 2, 3]])
        self.assertEqual(ops["flatten_empty_nodes"]["parameters"]["measured_empty_nodes"], 22)
        self.assertEqual(ops["flatten_empty_nodes"]["parameters"]["target_max_empty_nodes"], 4)
        self.assertEqual(ops["flatten_empty_nodes"]["parameters"]["measured_max_node_depth"], 23)
        self.assertEqual(ops["flatten_empty_nodes"]["parameters"]["target_max_node_depth"], 4)

        # Verify Markdown, SVG, repair-plan.json, and strict privacy (no PRIVATE names or host paths)
        saved_names = {p.name for p in out_dir.iterdir()}
        self.assertEqual(saved_names, {"report.json", "report.md", "report-card.svg", "repair-plan.json"})
        md_text = (out_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("## WebGPU / TSL Readiness", md_text)
        self.assertIn("webgpu_readiness.require_texture_compression", md_text)
        svg_bytes = (out_dir / "report-card.svg").read_bytes()
        ET.fromstring(svg_bytes)
        self.assertIn(b"WebGPU:", svg_bytes)
        for p in out_dir.iterdir():
            raw = p.read_bytes()
            self.assertNotIn(b"PRIVATE", raw)
            self.assertNotIn(str(ROOT).encode(), raw)

    def test_optimized_ktx2_meshopt_glb_passes_cleanly(self):
        write_optimized_webgpu_glb(self.asset, ktx2_size=512, geometry_ext="EXT_meshopt_compression")
        out_dir = self.folder / "opt-out"
        report, _ = self.run_gate(0, extra=("--repair-plan", "--out", out_dir))
        self.assertEqual(report["tool_version"], "0.2.0")
        self.assertEqual(report["repair_plan"], {"schema_version": "1.0", "needs_repair": False, "actions": []})

        wg = report["measurements"]["webgpu_readiness"]
        self.assertTrue(wg["textures"]["all_textures_compressed"])
        self.assertTrue(wg["textures"]["has_ktx2"])
        self.assertTrue(wg["geometry"]["has_meshopt"])
        self.assertTrue(wg["materials"]["pbr_materials_valid"])
        self.assertEqual(wg["materials"]["duplicate_material_count"], 0)
        self.assertEqual(wg["scene_graph"]["empty_node_count"], 0)
        self.assertEqual(wg["scene_graph"]["max_node_depth"], 1)
        self.assertTrue(all(c["status"] == "pass" for c in report["checks"]))
        ET.fromstring((out_dir / "report-card.svg").read_bytes())

    def test_webp_texture_compression_passes_all_variants(self):
        for name, img_bytes in (
            ("vp8", webp_vp8(64, 32)),
            ("vp8l", webp_vp8l(48, 24)),
            ("vp8x", webp_vp8x(128, 64)),
        ):
            with self.subTest(variant=name):
                doc, data = model()
                doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(img_bytes)})
                data += img_bytes
                doc["buffers"][0]["byteLength"] = len(data)
                doc["extensionsUsed"] = ["EXT_meshopt_compression", "EXT_texture_webp"]
                doc["images"] = [{"bufferView": 2, "mimeType": "image/webp"}]
                doc["textures"] = [{"extensions": {"EXT_texture_webp": {"source": 0}}}]
                doc["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
                doc["meshes"][0]["primitives"][0]["material"] = 0
                self.asset.write_bytes(encode(doc, data))
                report, _ = self.run_gate(0)
                wg = report["measurements"]["webgpu_readiness"]
                self.assertTrue(wg["textures"]["all_textures_compressed"])
                self.assertTrue(wg["textures"]["has_webp"])

    def test_png_fallback_covered_by_ktx2_extension_and_spoof_rejection(self):
        # 1. Legitimate fallback PNG covered by KTX2 extension source -> PASS
        doc, data = model()
        png_bytes = png(32, 32)
        ktx2_bytes = ktx2(32, 32)
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(png_bytes)})
        data += png_bytes
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(ktx2_bytes)})
        data += ktx2_bytes
        doc["buffers"][0]["byteLength"] = len(data)
        doc["extensionsUsed"] = ["EXT_meshopt_compression", "KHR_texture_basisu"]
        doc["images"] = [
            {"bufferView": 2, "mimeType": "image/png"},
            {"bufferView": 3, "mimeType": "image/ktx2"},
        ]
        doc["textures"] = [{"source": 0, "extensions": {"KHR_texture_basisu": {"source": 1}}}]
        doc["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
        doc["meshes"][0]["primitives"][0]["material"] = 0
        self.asset.write_bytes(encode(doc, data))
        report, _ = self.run_gate(0)
        self.assertTrue(report["measurements"]["webgpu_readiness"]["textures"]["all_textures_compressed"])

        # 2. Spoof: declaring KHR_texture_basisu with ONLY a PNG image -> FAIL
        doc2, data2 = model()
        doc2["bufferViews"].append({"buffer": 0, "byteOffset": len(data2), "byteLength": len(png_bytes)})
        data2 += png_bytes
        doc2["buffers"][0]["byteLength"] = len(data2)
        doc2["extensionsUsed"] = ["EXT_meshopt_compression", "KHR_texture_basisu"]
        doc2["images"] = [{"bufferView": 2, "mimeType": "image/png"}]
        doc2["textures"] = [{"source": 0}]
        doc2["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
        doc2["meshes"][0]["primitives"][0]["material"] = 0
        self.asset.write_bytes(encode(doc2, data2))
        report2, _ = self.run_gate(1, extra=("--repair-plan",))
        failed = [c["id"] for c in report2["checks"] if c["status"] == "fail"]
        self.assertIn("webgpu_readiness.require_texture_compression", failed)

    def test_jpeg_and_oversized_webgpu_texture_dimension_px(self):
        doc, data = model()
        jpg_bytes = jpeg(1024, 512)
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(jpg_bytes)})
        data += jpg_bytes
        doc["buffers"][0]["byteLength"] = len(data)
        doc["extensionsUsed"] = ["EXT_meshopt_compression"]
        doc["images"] = [{"bufferView": 2, "mimeType": "image/jpeg"}]
        doc["textures"] = [{"source": 0}]
        doc["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
        doc["meshes"][0]["primitives"][0]["material"] = 0
        self.asset.write_bytes(encode(doc, data))

        policy = copy.deepcopy(self.policy)
        policy["webgpu_readiness"]["max_texture_dimension_px"] = 512
        report, _ = self.run_gate(1, policy, extra=("--repair-plan",))
        failed = [c["id"] for c in report["checks"] if c["status"] == "fail"]
        self.assertEqual(
            failed,
            ["webgpu_readiness.require_texture_compression", "webgpu_readiness.max_texture_dimension_px"],
        )
        ops = [a["operation"] for a in report["repair_plan"]["actions"]]
        self.assertEqual(ops, ["compress_ktx2", "downscale_textures"])

    def test_draco_compressed_primitive_uses_accessor_min_max_bounds(self):
        doc, data = model()
        ktx2_bytes = ktx2(256, 256)
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(ktx2_bytes)})
        data += ktx2_bytes
        doc["buffers"][0]["byteLength"] = len(data)
        doc["extensionsUsed"] = ["KHR_draco_mesh_compression", "KHR_texture_basisu"]
        # Remove POSITION bufferView to mimic Draco-encoded primitive with glTF 2.0 min/max
        del doc["accessors"][0]["bufferView"]
        doc["meshes"][0]["primitives"][0]["extensions"] = {
            "KHR_draco_mesh_compression": {"bufferView": 0, "attributes": {"POSITION": 0}},
        }
        doc["images"] = [{"bufferView": 2, "mimeType": "image/ktx2"}]
        doc["textures"] = [{"extensions": {"KHR_texture_basisu": {"source": 0}}}]
        doc["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
        doc["meshes"][0]["primitives"][0]["material"] = 0
        self.asset.write_bytes(encode(doc, data))

        report, _ = self.run_gate(0)
        self.assertEqual(report["measurements"]["dimensions_m"], [1.0, 2.0, 3.0])
        self.assertEqual(report["measurements"]["webgpu_readiness"]["bounds_basis"], "accessor_min_max")
        self.assertTrue(any("POSITION accessor min/max" in lim for lim in report["limitations"]))

    def test_require_pbr_materials_detects_missing_and_invalid_definitions(self):
        # 1. Primitive missing material
        write_optimized_webgpu_glb(self.asset)
        doc, data = model()
        ktx2_bytes = ktx2(64, 64)
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(ktx2_bytes)})
        data += ktx2_bytes
        doc["buffers"][0]["byteLength"] = len(data)
        doc["extensionsUsed"] = ["EXT_meshopt_compression", "KHR_texture_basisu"]
        doc["images"] = [{"bufferView": 2, "mimeType": "image/ktx2"}]
        doc["textures"] = [{"extensions": {"KHR_texture_basisu": {"source": 0}}}]
        self.asset.write_bytes(encode(doc, data))
        report, _ = self.run_gate(1, extra=("--repair-plan",))
        self.assertIn("webgpu_readiness.require_pbr_materials", [c["id"] for c in report["checks"] if c["status"] == "fail"])
        self.assertEqual(report["repair_plan"]["actions"][0]["operation"], "assign_pbr_materials")

        # 2. Material missing pbrMetallicRoughness
        doc["materials"] = [{"name": "NoPBR"}]
        doc["meshes"][0]["primitives"][0]["material"] = 0
        self.asset.write_bytes(encode(doc, data))
        report2, _ = self.run_gate(1, extra=("--repair-plan",))
        self.assertEqual(report2["measurements"]["webgpu_readiness"]["materials"]["invalid_pbr_material_indices"], [0])

        # 3. Material referencing out-of-range texture index
        doc["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 99}}}]
        self.asset.write_bytes(encode(doc, data))
        report3, _ = self.run_gate(1, extra=("--repair-plan",))
        self.assertEqual(report3["measurements"]["webgpu_readiness"]["materials"]["invalid_texture_ref_material_indices"], [0])

    def test_duplicate_material_canonicalization_ignores_names_and_defaults(self):
        doc, data = model()
        doc["extensionsUsed"] = ["EXT_meshopt_compression"]
        doc["materials"] = [
            {"name": "MatA", "pbrMetallicRoughness": {}},
            {
                "name": "MatB",
                "alphaMode": "OPAQUE",
                "doubleSided": False,
                "emissiveFactor": [0, 0, 0],
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1, 1, 1, 1],
                    "metallicFactor": 1.0,
                    "roughnessFactor": 1.0,
                },
            },
        ]
        doc["meshes"][0]["primitives"][0]["material"] = 0
        self.asset.write_bytes(encode(doc, data))
        report, _ = self.run_gate(1, extra=("--repair-plan",))
        mats = report["measurements"]["webgpu_readiness"]["materials"]
        self.assertEqual(mats["duplicate_material_count"], 1)
        self.assertEqual(mats["duplicate_material_groups"], [[0, 1]])

        # Distinct roughnessFactor -> 0 duplicates -> PASS
        doc["materials"][1]["pbrMetallicRoughness"]["roughnessFactor"] = 0.5
        self.asset.write_bytes(encode(doc, data))
        report2, _ = self.run_gate(0)
        self.assertEqual(report2["measurements"]["webgpu_readiness"]["materials"]["duplicate_material_count"], 0)

    def test_light_and_camera_nodes_are_not_counted_as_empty(self):
        doc, data = model()
        doc["extensionsUsed"] = ["EXT_meshopt_compression", "KHR_lights_punctual"]
        doc["materials"] = [{"pbrMetallicRoughness": {"roughnessFactor": 0.5}}]
        doc["meshes"][0]["primitives"][0]["material"] = 0
        doc["cameras"] = [{"type": "perspective", "perspective": {"yfov": 0.7, "znear": 0.01}}]
        doc["nodes"] = [
            {"mesh": 0},
            {"camera": 0},
            {"extensions": {"KHR_lights_punctual": {"light": 0}}},
            {"translation": [1, 0, 0]},  # single empty node
        ]
        doc["scenes"] = [{"nodes": [0, 1, 2, 3]}]
        self.asset.write_bytes(encode(doc, data))
        report, _ = self.run_gate(0)
        sg = report["measurements"]["webgpu_readiness"]["scene_graph"]
        self.assertEqual(sg["total_nodes"], 4)
        self.assertEqual(sg["empty_node_count"], 1)
        self.assertEqual(sg["empty_node_ratio"], 0.25)
        self.assertEqual(sg["max_node_depth"], 1)

    def test_webgpu_readiness_still_rejects_unknown_extensions_and_animations(self):
        write_optimized_webgpu_glb(self.asset)
        for mut in (
            lambda d: d["extensionsUsed"].append("VENDOR_unknown_transform"),
            lambda d: d.update(animations=[{"channels": [], "samplers": []}]),
        ):
            with self.subTest(mut=mut):
                doc, data = model()
                doc["extensionsUsed"] = ["EXT_meshopt_compression"]
                mut(doc)
                self.asset.write_bytes(encode(doc, data))
                report, _ = self.run_gate(2)
                self.assertEqual(report["errors"][0]["code"], "E_UNSUPPORTED")

    def test_webgpu_readiness_contract_schema_validation(self):
        write_optimized_webgpu_glb(self.asset)
        bad_blocks = [
            "not-a-dict",
            {"unknown_flag": True},
            {"require_texture_compression": 1},
            {"require_geometry_compression": "yes"},
            {"require_pbr_materials": None},
            {"max_texture_dimension_px": True},
            {"max_texture_dimension_px": -1},
            {"max_duplicate_materials": 1.5},
            {"max_empty_nodes": -5},
            {"max_empty_node_ratio": True},
            {"max_empty_node_ratio": 1.5},
            {"max_empty_node_ratio": -0.1},
            {"max_empty_node_ratio": float("nan")},
            {"max_node_depth": -1},
        ]
        for block in bad_blocks:
            with self.subTest(block=block):
                policy = copy.deepcopy(self.policy)
                policy["webgpu_readiness"] = block
                report, _ = self.run_gate(2, policy)
                self.assertEqual(report["errors"][0]["code"], "E_CONTRACT")

    def test_backward_compatibility_without_webgpu_readiness(self):
        # 1. Without webgpu_readiness, KTX2+Meshopt GLB remains E_UNSUPPORTED (exit 2)
        write_optimized_webgpu_glb(self.asset)
        report_legacy, _ = self.run_gate(2, contract())
        self.assertEqual(report_legacy["errors"][0]["code"], "E_UNSUPPORTED")

        # 2. Without webgpu_readiness, standard GLB has no webgpu_readiness keys
        write_glb(self.asset)
        report_box, _ = self.run_gate(0, contract())
        self.assertNotIn("webgpu_readiness", report_box["measurements"])
        self.assertFalse(any(c["id"].startswith("webgpu_readiness.") for c in report_box["checks"]))

    def test_webgpu_demo_script_end_to_end(self):
        out_dir = self.folder / "demo-out"
        proc = subprocess.run(
            [sys.executable, "-B", str(DEMO_SCRIPT), "--out", str(out_dir), "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.stderr, "")
        summary = json.loads(proc.stdout)
        self.assertEqual(summary["bloated"]["exit_code"], 1)
        self.assertTrue(summary["bloated"]["unchanged"])
        self.assertEqual(
            summary["bloated"]["repair_operations"],
            ["compress_ktx2", "compress_meshopt", "dedupe_materials", "flatten_empty_nodes"],
        )
        self.assertEqual(summary["optimized"]["exit_code"], 0)
        self.assertTrue(summary["optimized"]["unchanged"])
        self.assertEqual(summary["optimized"]["repair_operations"], [])

        # Existing output directory must be refused
        proc2 = subprocess.run(
            [sys.executable, "-B", str(DEMO_SCRIPT), "--out", str(out_dir)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
        )
        self.assertNotEqual(proc2.returncode, 0)


if __name__ == "__main__":
    unittest.main()
