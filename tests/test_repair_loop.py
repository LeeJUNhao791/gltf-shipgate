import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "examples" / "repair-loop" / "run-repair-loop.py"


class RepairLoopExampleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix=".test-repair-loop-", dir=ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def test_end_to_end_repair_loop_script_passes(self):
        out_dir = self.folder / "loop-out"
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--out", str(out_dir), "--json"],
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
        saved_summary = json.loads((out_dir / "loop-summary.json").read_text(encoding="utf-8"))
        self.assertEqual(saved_summary, summary)

        # Before asset failed with exit 1 and was never mutated
        self.assertEqual(summary["before_exit_code"], 1)
        self.assertTrue(summary["before_unchanged"])
        self.assertNotEqual(summary["before_sha256"], summary["after_sha256"])

        # Deterministic repair-plan.json emitted on failure
        before_plan = json.loads((out_dir / "before-static" / "repair-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(before_plan, summary["before_repair_plan"])
        self.assertEqual(before_plan["schema_version"], "1.0")
        self.assertTrue(before_plan["needs_repair"])
        ops = [a["operation"] for a in before_plan["actions"]]
        self.assertEqual(ops, ["uniform_scale", "translate_y", "translate_xz"])
        self.assertEqual(before_plan["actions"][0]["parameters"]["scale_factor"], 0.5)
        self.assertEqual(before_plan["actions"][1]["parameters"]["delta_y"], -0.25)
        self.assertEqual(before_plan["actions"][2]["parameters"]["delta_x"], -0.5)
        self.assertEqual(before_plan["actions"][2]["parameters"]["delta_z"], 0.25)

        # Repaired asset passes gltf-shipgate check with exit 0 and empty repair plan
        self.assertEqual(summary["after_exit_code"], 0)
        after_plan = json.loads((out_dir / "after-static" / "repair-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(after_plan, summary["after_repair_plan"])
        self.assertEqual(after_plan, {"schema_version": "1.0", "needs_repair": False, "actions": []})

        # Next-step glstage-diff instructions present
        next_steps = summary["next_steps_glstage_diff"]
        self.assertEqual(next_steps["requires"], "glstage >= 0.1.0-preview.2")
        self.assertEqual(next_steps["outputs"], ["diff.json", "pr-comment.md"])
        self.assertTrue(any("glstage-diff" in cmd for cmd in next_steps["commands"]))

    def test_refuses_existing_output_directory(self):
        existing = self.folder / "already-exists"
        existing.mkdir()
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--out", str(existing)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1"),
        )
        self.assertNotEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
