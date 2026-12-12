# Closed-Loop Repair & 7-View PR Comparison Example

This example demonstrates the complete four-step workflow connecting
`gltf-shipgate --repair-plan` with `glstage` and `glstage-diff`:

1. **Detect & Plan (`gltf-shipgate check --repair-plan`)**: Run the read-only
   static contract check against `before.glb` to catch scale, grounding, or
   placement violations and emit a deterministic `repair-plan.json`.
2. **Apply Deterministic Transform**: Read `repair-plan.json` (in this demo,
   `run-repair-loop.py` wraps the active scene root with the exact `scale` and
   `translation` parameters; in production, an AI coding agent or DCC script
   applies the same numeric parameters) and write a new `after.glb` without
   modifying `before.glb`.
3. **Re-Gate (`gltf-shipgate check --repair-plan`)**: Re-run the static check on
   `after.glb` and verify exit `0` with `needs_repair: false` and `actions: []`.
4. **7-View Visual Diff (`glstage` + `glstage-diff`)**: Render both `before.glb`
   and `after.glb` into seven fixed camera views and run `glstage-diff` to
   produce `diff.json` and `pr-comment.md` for GitHub PR reviews.

## Run the Offline Demo Locally

No Node.js dependency or network access is required for steps 1–3:

```sh
python -B examples/repair-loop/run-repair-loop.py --out reports/repair-loop-demo
```

Choose a new `--out` directory on each run (existing directories are refused).
Inspect `reports/repair-loop-demo/before-static/repair-plan.json`,
`reports/repair-loop-demo/after-static/repair-plan.json`, and
`reports/repair-loop-demo/loop-summary.json`.

## Optional Step 4: 7-View Visual Diff (`glstage >= 0.1.0-preview.2`)

Once `glstage >= 0.1.0-preview.2` is installed (the first release shipping
`glstage-diff`), render both assets and generate the PR comparison table:

```sh
glstage reports/repair-loop-demo/before.glb --out reports/repair-loop-demo/before-render
glstage reports/repair-loop-demo/after.glb --out reports/repair-loop-demo/after-render
glstage-diff reports/repair-loop-demo/before-render reports/repair-loop-demo/after-render --out reports/repair-loop-demo/diff-out
```

This writes `diff.json` and `pr-comment.md` under `diff-out/`. See
[pr-gate.yml.example](pr-gate.yml.example) for a complete GitHub Actions PR
workflow template.
