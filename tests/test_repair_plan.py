import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tests.fixtures import contract, write_glb


ROOT = Path(__file__).resolve().parents[1]


class RepairPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix=".test-repair-", dir=ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.asset = self.folder / "PRIVATE_asset.glb"
        self.contract_path = self.folder / "PRIVATE_contract.json"
        write_glb(self.asset)
        self.policy = contract()

    def run_gate(self, expected, policy=None, extra=(), timeout=10):
        self.contract_path.write_text(json.dumps(self.policy if policy is None else policy), encoding="utf-8")
        before = self.asset.read_bytes()
        process = subprocess.run(
            [sys.executable, "-B", "-m", "gltf_shipgate", "check", str(self.asset),
             "--contract", str(self.contract_path), *map(str, extra)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=timeout,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
        )
        self.assertEqual(process.returncode, expected, process.stdout + process.stderr)
        self.assertEqual(process.stderr, "")
        self.assertEqual(self.asset.read_bytes(), before)
        report = json.loads(process.stdout)
        self.assertEqual(report["exit_code"], expected)
        return report, process.stdout

    def test_passing_model_needs_no_repair_and_writes_repair_plan_file(self):
        report_default, _ = self.run_gate(0)
        self.assertNotIn("repair_plan", report_default)

        out = self.folder / "pass-out"
        report, stdout = self.run_gate(0, extra=("--repair-plan", "--out", out))
        self.assertEqual(report["repair_plan"], {
            "schema_version": "1.0",
            "needs_repair": False,
            "actions": [],
        })
        self.assertEqual(
            set(p.name for p in out.iterdir()),
            {"report.json", "report.md", "report-card.svg", "repair-plan.json"},
        )
        saved_plan = json.loads((out / "repair-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(saved_plan, report["repair_plan"])
        self.assertNotIn("PRIVATE", stdout)

    def test_1000x_scale_mismatch_emits_exact_uniform_scale(self):
        policy = copy.deepcopy(self.policy)
        policy["dimensions_m"]["expected"] = [0.001, 0.002, 0.003]
        policy["origin_to_center_m"] = {
            "min": [-0.000001, 0.000999, -0.000001],
            "max": [0.000001, 0.001001, 0.000001],
        }
        report, _ = self.run_gate(1, policy, extra=("--repair-plan",))
        plan = report["repair_plan"]
        self.assertEqual(plan["schema_version"], "1.0")
        self.assertTrue(plan["needs_repair"])
        self.assertEqual(len(plan["actions"]), 1)
        action = plan["actions"][0]
        self.assertEqual(action["id"], "uniform-scale")
        self.assertEqual(action["check"], "dimensions_m")
        self.assertEqual(action["severity"], "error")
        self.assertEqual(action["target"], "scene_root")
        self.assertEqual(action["operation"], "uniform_scale")
        self.assertEqual(action["parameters"]["scale_factor"], 0.001)
        self.assertTrue(action["rationale"])

    def test_non_uniform_dimension_mismatch_emits_per_axis_scale(self):
        policy = copy.deepcopy(self.policy)
        policy["dimensions_m"]["expected"] = [1, 2, 4]
        report, _ = self.run_gate(1, policy, extra=("--repair-plan",))
        plan = report["repair_plan"]
        self.assertTrue(plan["needs_repair"])
        action = plan["actions"][0]
        self.assertEqual(action["operation"], "non_uniform_scale")
        self.assertEqual(action["parameters"]["scale_x"], 1.0)
        self.assertEqual(action["parameters"]["scale_y"], 1.0)
        self.assertAlmostEqual(action["parameters"]["scale_z"], 4.0 / 3.0, places=9)

    def test_floating_model_emits_exact_delta_y(self):
        write_glb(self.asset, lambda d: d["nodes"][0].update(translation=[0, 0.2, 0]))
        report, _ = self.run_gate(1, extra=("--repair-plan",))
        plan = report["repair_plan"]
        self.assertTrue(plan["needs_repair"])
        self.assertEqual(len(plan["actions"]), 1)
        action = plan["actions"][0]
        self.assertEqual(action["operation"], "translate_y")
        self.assertEqual(action["check"], "ground_min_y_m")
        self.assertEqual(action["parameters"]["delta_y"], -0.2)
        self.assertEqual(action["parameters"]["target_min_y_m"], 0.0)

    def test_off_center_xz_model_emits_exact_delta_x_and_delta_z(self):
        write_glb(self.asset, lambda d: d["nodes"][0].update(translation=[0.5, 0, -1.25]))
        report, _ = self.run_gate(1, extra=("--repair-plan",))
        plan = report["repair_plan"]
        self.assertTrue(plan["needs_repair"])
        self.assertEqual(len(plan["actions"]), 1)
        action = plan["actions"][0]
        self.assertEqual(action["operation"], "translate_xz")
        self.assertEqual(action["check"], "origin_to_center_m")
        self.assertEqual(action["parameters"]["delta_x"], -0.5)
        self.assertEqual(action["parameters"]["delta_z"], 1.25)

    def test_over_budget_models_emit_resource_actions(self):
        write_glb(self.asset, textured=True)
        policy = copy.deepcopy(self.policy)
        policy["budgets"].update(
            max_triangles=6,
            max_draw_calls=0,
            max_texture_dimension=4,
            max_texture_vram_bytes=100,
            max_file_bytes=500,
        )
        report, stdout1 = self.run_gate(1, policy, extra=("--repair-plan",))
        _, stdout2 = self.run_gate(1, policy, extra=("--repair-plan",))
        self.assertEqual(stdout1, stdout2)

        plan = report["repair_plan"]
        self.assertTrue(plan["needs_repair"])
        ops = {a["operation"]: a for a in plan["actions"]}
        self.assertEqual(
            [a["operation"] for a in plan["actions"]],
            ["decimate_mesh", "merge_primitives", "downscale_textures", "reduce_file_size"],
        )
        self.assertEqual(ops["decimate_mesh"]["parameters"]["target_max_triangles"], 6)
        self.assertEqual(ops["decimate_mesh"]["parameters"]["target_ratio"], 0.5)
        self.assertEqual(ops["merge_primitives"]["parameters"]["target_max_draw_calls"], 0)
        self.assertEqual(ops["downscale_textures"]["parameters"]["target_max_texture_bytes"], 100)
        self.assertEqual(ops["downscale_textures"]["parameters"]["target_max_texture_dimension"], 4)
        self.assertEqual(ops["reduce_file_size"]["parameters"]["target_max_file_bytes"], 500)
        self.assertGreater(ops["reduce_file_size"]["parameters"]["excess_bytes"], 0)

    def test_combined_failures_are_ordered_deterministically(self):
        write_glb(self.asset, lambda d: d["nodes"][0].update(translation=[2.0, 0.5, -1.0]))
        policy = copy.deepcopy(self.policy)
        policy["dimensions_m"]["expected"] = [0.5, 1.0, 1.5]
        policy["origin_to_center_m"] = {
            "min": [-0.000001, 0.499999, -0.000001],
            "max": [0.000001, 0.500001, 0.000001],
        }
        policy["budgets"]["max_triangles"] = 6
        report, _ = self.run_gate(1, policy, extra=("--repair-plan",))
        plan = report["repair_plan"]
        self.assertEqual(
            [a["operation"] for a in plan["actions"]],
            ["uniform_scale", "translate_y", "translate_xz", "decimate_mesh"],
        )
        self.assertEqual(plan["actions"][0]["parameters"]["scale_factor"], 0.5)
        # Post-scale min_y is 0.5 * 0.5 = 0.25 -> delta_y = -0.25
        self.assertEqual(plan["actions"][1]["parameters"]["delta_y"], -0.25)
        # Post-scale center XZ is (1.0, -0.5) -> delta_x = -1.0, delta_z = 0.5
        self.assertEqual(plan["actions"][2]["parameters"]["delta_x"], -1.0)
        self.assertEqual(plan["actions"][2]["parameters"]["delta_z"], 0.5)

    def test_unable_asset_withholds_repair_plan(self):
        write_glb(self.asset, lambda d: d.update(extensionsUsed=["KHR_draco_mesh_compression"]))
        out = self.folder / "unable-out"
        report, _ = self.run_gate(2, extra=("--repair-plan", "--out", out))
        self.assertIsNone(report["repair_plan"])
        self.assertFalse((out / "repair-plan.json").exists())


if __name__ == "__main__":
    unittest.main()
