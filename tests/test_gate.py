import base64
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock
import xml.etree.ElementTree as ET

from tests.fixtures import contract, encode, model, png, write_glb


ROOT = Path(__file__).resolve().parents[1]


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix=".test-", dir=ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.asset = self.folder / "PRIVATE_customer_asset.glb"
        self.contract_path = self.folder / "PRIVATE_customer_contract.json"
        write_glb(self.asset)
        self.policy = contract()

    def run_gate(self, expected, policy=None, extra=(), timeout=10):
        self.contract_path.write_text(json.dumps(self.policy if policy is None else policy), encoding="utf-8")
        before = {p: p.read_bytes() for p in (self.asset, self.contract_path)}
        try:
            process = subprocess.run(
                [sys.executable, "-B", "-m", "gltf_shipgate", "check", str(self.asset),
                 "--contract", str(self.contract_path), *map(str, extra)],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
                env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
            )
        except subprocess.TimeoutExpired:
            self.fail(f"CLI exceeded the {timeout}s regression completion bound")
        self.assertEqual(process.returncode, expected, process.stdout + process.stderr)
        self.assertEqual(process.stderr, "")
        report = json.loads(process.stdout)
        self.assertEqual(report["exit_code"], expected)
        self.assertEqual(report["status"], {0: "pass", 1: "fail", 2: "unable"}[expected])
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw)
        return report, process.stdout

    def test_positive_explicit_contract_and_hash(self):
        report, _ = self.run_gate(0)
        self.assertEqual(report["measurements"]["dimensions_m"], [1, 2, 3])
        self.assertEqual(report["asset_sha256"], hashlib.sha256(self.asset.read_bytes()).hexdigest())
        self.assertTrue(report["checks"])
        self.assertTrue(all(c["status"] == "pass" for c in report["checks"]))
        self.assertTrue(all("measured" in c and "expected" in c for c in report["checks"]))

    def test_wrong_dimensions_and_1000x_mismatch(self):
        for values in ([1, 2, 4], [.001, .002, .003]):
            with self.subTest(values=values):
                policy = copy.deepcopy(self.policy)
                policy["dimensions_m"]["expected"] = values
                report, _ = self.run_gate(1, policy)
                self.assertTrue(any(c["id"].startswith("dimensions_m.") and c["status"] == "fail"
                                    for c in report["checks"]))

    def test_floating_asset_fails_ground_and_origin_policy(self):
        write_glb(self.asset, lambda d: d["nodes"][0].update(translation=[0, .2, 0]))
        report, _ = self.run_gate(1)
        failed = [c["id"] for c in report["checks"] if c["status"] == "fail"]
        self.assertIn("ground_min_y_m", failed)
        self.assertIn("origin_to_center_m.y", failed)

    def test_each_resource_budget_is_enforced(self):
        write_glb(self.asset, textured=True)
        for key in self.policy["budgets"]:
            with self.subTest(key=key):
                policy = copy.deepcopy(self.policy)
                policy["budgets"][key] = 0
                report, _ = self.run_gate(1, policy)
                self.assertEqual([c["id"] for c in report["checks"] if c["status"] == "fail"], [key])
        report, _ = self.run_gate(0)
        self.assertEqual(report["measurements"]["resources"]["texture_vram_bytes_estimate"], 171)
        self.assertEqual(report["measurements"]["resources"]["max_texture_dimension"], 8)

    def test_png_bit_depth_estimates_round_per_image_and_explain_basis(self):
        reports = []
        for bit_depth, count, expected in ((8, 1, 171), (16, 1, 341), (8, 2, 342), (16, 2, 682)):
            with self.subTest(bit_depth=bit_depth, count=count):
                image = base64.b64encode(png(bit_depth=bit_depth)).decode("ascii")
                write_glb(self.asset, lambda d: d.update(images=[{"uri": "data:image/png;base64," + image}] * count))
                output = self.folder / f"png-{bit_depth}-{count}"
                report, _ = self.run_gate(0 if expected <= 171 else 1, extra=("--out", output))
                self.assertEqual(report["measurements"]["resources"]["texture_vram_bytes_estimate"], expected)
                memory = next(c for c in report["checks"] if c["id"] == "max_texture_vram_bytes")
                self.assertEqual(memory["measured"], expected)
                self.assertEqual(memory["expected"], {"max": 171})
                reports.append((report, output))
                policy = copy.deepcopy(self.policy)
                policy["budgets"]["max_texture_vram_bytes"] = expected
                self.run_gate(0, policy)
        for report, output in reports:
            basis = next(text for text in report["limitations"] if text.startswith("Texture memory"))
            self.assertIn("16-bit PNG", basis)
            self.assertIn("B=8", basis)
            self.assertIn("B=4", basis)
            self.assertIn("int(round(width * height * B * (4.0 / 3.0)))", basis)
            self.assertIn(basis, (output / "report.md").read_text(encoding="utf-8"))

    def test_nested_transform_including_rotation_uses_world_frame(self):
        def transformed(doc):
            doc["nodes"] = [{"children": [1], "translation": [5, 10, -2],
                              "rotation": [0, 0, math.sqrt(.5), math.sqrt(.5)]},
                             {"mesh": 0, "scale": [2, 1, 1]}]
        write_glb(self.asset, transformed)
        self.policy["dimensions_m"]["expected"] = [2, 2, 3]
        self.policy["ground_min_y_m"] = {"min": 8.999999, "max": 9.000001}
        self.policy["origin_to_center_m"] = {"min": [3.999999, 9.999999, -2.000001],
                                            "max": [4.000001, 10.000001, -1.999999]}
        report, _ = self.run_gate(0)
        for actual, expected in zip(report["measurements"]["world_bounds_m"]["min"], [3, 9, -3.5]):
            self.assertAlmostEqual(actual, expected, places=8)

    def test_column_major_matrix_transform(self):
        write_glb(self.asset, lambda d: d["nodes"][0].update(
            matrix=[2, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]))
        self.policy["dimensions_m"]["expected"] = [2, 2, 3]
        self.run_gate(0)

    def test_shared_mesh_instances_count_and_expand_bounds(self):
        def instanced(doc):
            doc["nodes"] = [{"mesh": 0}, {"mesh": 0, "translation": [2, 0, 0]}]
            doc["scenes"][0]["nodes"] = [0, 1]
        write_glb(self.asset, instanced)
        self.policy["dimensions_m"]["expected"] = [3, 2, 3]
        self.policy["origin_to_center_m"]["min"][0] = .999999
        self.policy["origin_to_center_m"]["max"][0] = 1.000001
        self.policy["budgets"].update(max_triangles=24, max_draw_calls=2)
        report, _ = self.run_gate(0)
        self.assertEqual(report["measurements"]["resources"]["triangles"], 24)
        self.assertEqual(report["measurements"]["resources"]["draw_calls_estimate"], 2)

    def test_unused_diamond_and_repeated_children_are_invalid(self):
        for unused in ([{"children": [2, 3]}, {"children": [4]}, {"children": [4]}, {}],
                       [{"children": [2, 2]}, {}], [{"children": [99]}],
                       [{"children": [2]}, {"children": [1]}]):
            with self.subTest(unused=unused):
                write_glb(self.asset, lambda d: d["nodes"].extend(unused))
                report, _ = self.run_gate(2)
                self.assertEqual(report["errors"][0]["code"], "E_ASSET")

    def test_unused_exponential_dag_completes_with_unable(self):
        def unused_dag(doc):
            doc["nodes"].extend({"children": [i + 1, i + 2]} for i in range(1, 34))
            doc["nodes"].extend([{}, {}])
        write_glb(self.asset, unused_dag)
        self.run_gate(2, timeout=5)

    def test_invalid_roots_in_unselected_scenes_are_unable(self):
        for roots in ([True], [0.0], [-1], [99], [0, 0], [1], "0"):
            with self.subTest(roots=roots):
                def invalid_scene(doc):
                    doc["nodes"].extend([{"mesh": 0}, {"children": [1]}])
                    doc["scenes"].append({"nodes": roots})
                write_glb(self.asset, invalid_scene)
                report, _ = self.run_gate(2)
                self.assertEqual(report["errors"][0]["code"], "E_ASSET")

    def test_empty_unselected_scenes_are_valid(self):
        write_glb(self.asset, lambda d: d["scenes"].extend([{}, {"nodes": []}]))
        self.run_gate(0)

    def test_same_root_in_different_scenes_is_valid(self):
        write_glb(self.asset, lambda d: d["scenes"].append({"nodes": [0]}))
        self.run_gate(0)

    def test_unsupported_animation_skin_and_compression_are_not_passes(self):
        changes = [lambda d: d.update(animations=[{"channels": [], "samplers": []}]),
                   lambda d: d.update(skins=[{"joints": [0]}]),
                   lambda d: d.update(extensionsUsed=["KHR_draco_mesh_compression"]),
                   lambda d: d["meshes"][0]["primitives"][0].update(
                       extensions={"EXT_meshopt_compression": {}})]
        for change in changes:
            with self.subTest(change=changes.index(change)):
                write_glb(self.asset, change)
                report, _ = self.run_gate(2)
                self.assertIsNone(report["measurements"])
                self.assertEqual(report["checks"], [])
                self.assertEqual(report["errors"][0]["code"], "E_UNSUPPORTED")

    def test_unknown_extensions_do_not_silently_change_contract_semantics(self):
        write_glb(self.asset, lambda d: d.update(extensionsUsed=["VENDOR_unknown_transform"]))
        self.run_gate(2)

    def test_empty_output_argument_is_refused(self):
        self.run_gate(2, extra=("--out", ""))

    def test_malformed_glb_and_out_of_bounds_accessor(self):
        cases = [b"bad glb", encode({"asset": {"version": "2.0"}}, b"1234")]
        doc, data = model()
        doc["accessors"][0]["count"] = 900
        cases.append(encode(doc, data))
        doc, data = model()
        doc["nodes"][0]["children"] = [0]
        cases.append(encode(doc, data))
        for payload in cases:
            with self.subTest(size=len(payload)):
                self.asset.write_bytes(payload)
                report, _ = self.run_gate(2)
                self.assertIsNone(report["measurements"])

    def test_contract_schema_is_closed_and_finite(self):
        invalid = []
        for field, value in [("schema_version", True), ("schema_version", 2), ("colliders", []),
                             ("dimensions_m", {"expected": [1, 2, 3], "tolerance": -1})]:
            policy = copy.deepcopy(self.policy)
            policy[field] = value
            invalid.append(policy)
        policy = copy.deepcopy(self.policy)
        policy["dimensions_m"]["expected"][0] = float("nan")
        invalid.append(policy)
        policy = copy.deepcopy(self.policy)
        policy["budgets"]["max_triangles"] = 1.5
        invalid.append(policy)
        policy = copy.deepcopy(self.policy)
        policy["origin_to_center_m"]["min"][0] = 10
        invalid.append(policy)
        for policy in invalid:
            with self.subTest(policy=policy):
                report, _ = self.run_gate(2, policy)
                self.assertEqual(report["errors"][0]["code"], "E_CONTRACT")

    def test_duplicate_and_malformed_contracts_are_json_unable(self):
        for raw in ('{"schema_version":1,"schema_version":1}', 'broken', '[]'):
            self.contract_path.write_text(raw, encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", "-m", "gltf_shipgate", "check", str(self.asset),
                                     "--contract", str(self.contract_path)], cwd=ROOT,
                                    capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)["errors"][0]["code"], "E_CONTRACT")

    def test_determinism_privacy_and_create_only_reports(self):
        write_glb(self.asset, lambda d: d.update(extras={"private": "PRIVATE_metadata"}))
        out = self.folder / "new-report"
        report, stdout = self.run_gate(0, extra=("--out", out))
        report2, stdout2 = self.run_gate(0)
        self.assertEqual(stdout, stdout2)
        self.assertEqual(report, report2)
        alternate = self.folder / "different-name.glb"
        alternate.write_bytes(self.asset.read_bytes())
        self.asset = alternate
        _, moved_stdout = self.run_gate(0)
        self.assertEqual(moved_stdout, stdout)
        self.assertEqual((out / "report.json").read_text(encoding="utf-8"), stdout)
        saved = {p: p.read_bytes() for p in out.iterdir()}
        self.assertEqual(set(p.name for p in saved), {"report.json", "report.md", "report-card.svg"})
        ET.fromstring((out / "report-card.svg").read_bytes())
        for raw in [stdout.encode(), *saved.values()]:
            self.assertNotIn(b"PRIVATE", raw)
            self.assertNotIn(str(ROOT).encode(), raw)
            self.assertNotIn(b"private image", raw)
        report, _ = self.run_gate(2, extra=("--out", out))
        self.assertEqual(report["errors"][0]["code"], "E_OUTPUT_EXISTS")
        self.assertEqual({p: p.read_bytes() for p in out.iterdir()}, saved)

    def test_empty_existing_output_is_also_refused(self):
        out = self.folder / "empty"
        out.mkdir()
        self.run_gate(2, extra=("--out", out))
        self.assertEqual(list(out.iterdir()), [])

    def test_unsafe_external_images_refused_without_network_or_path_leaks(self):
        for uri in ("https://example.invalid/PRIVATE.png", "../PRIVATE.png", "file:///PRIVATE.png"):
            write_glb(self.asset, lambda d: d.update(images=[{"uri": uri}]))
            report, stdout = self.run_gate(2)
            self.assertNotIn("PRIVATE", stdout)
            self.assertIsNone(report["measurements"])
        from gltf_shipgate.cli import main
        self.contract_path.write_text(json.dumps(self.policy), encoding="utf-8")
        with mock.patch("socket.socket", side_effect=AssertionError("Network socket opened")), redirect_stdout(io.StringIO()):
            self.assertEqual(main(["check", str(self.asset), "--contract", str(self.contract_path)]), 2)

    def test_invalid_arguments_have_json_exit_two(self):
        result = subprocess.run([sys.executable, "-B", "-m", "gltf_shipgate", "check", str(self.asset)],
                                cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "unable")
        self.assertEqual(result.stderr, "")

    def test_real_cad_retained_bytes_and_y_up_contract(self):
        self.asset = ROOT / "examples" / "ribbed-bracket.glb"
        self.assertEqual(hashlib.sha256(self.asset.read_bytes()).hexdigest(),
                         "f03e4ea258ee833b745003156564cd8f1314cef8c6813b56cb6271c1506580cb")
        policy = json.loads((ROOT / "examples" / "ribbed-bracket.contract.json").read_text(encoding="utf-8"))
        report, _ = self.run_gate(0, policy)
        for actual, expected in zip(report["measurements"]["dimensions_m"], [.057, .035, .029]):
            self.assertAlmostEqual(actual, expected, places=8)
        self.assertEqual(report["measurements"]["resources"]["triangles"], 1044)


if __name__ == "__main__":
    unittest.main()
