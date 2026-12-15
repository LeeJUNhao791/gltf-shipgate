# gltf-shipgate

[简体中文](README.zh-CN.md) · Python 3.11+ · MIT · 0.2.0

[![CI](https://github.com/LeeJUNhao791/gltf-shipgate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LeeJUNhao791/gltf-shipgate/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LeeJUNhao791/gltf-shipgate?include_prereleases)](https://github.com/LeeJUNhao791/gltf-shipgate/releases)
[![MIT License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Check a static GLB against one explicit contract: dimensions, ground placement,
scene-origin/AABB-centre placement, triangles, estimated draw calls, texture
memory, and optional **WebGPU / TSL & AI-3D pipeline readiness** checks
(KTX2/WebP texture compression, Meshopt/Draco geometry compression, valid PBR
materials, canonical duplicate material detection, empty wrapper nodes, and
scene-graph depth). Each JSON check contains its measured value, expected value
and result. The core has no third-party installation dependencies and makes no
network requests.

![15-second edited transcript of actual WebGPU readiness fail, 4-action repair plan, and pass CLI checks](docs/assets/webgpu-readiness-demo.gif)

[Full offline WebGPU readiness transcript](docs/assets/webgpu-readiness-transcript.txt)
and [reproducible demo script](examples/run_webgpu_demo.py). This is a 15-second
edited transcript rendered from actual offline CLI checks on synthetic GLBs
(0.414 s combined runtime), not a real-time browser recording or WebGPU runtime
benchmark.

![15-second edited transcript of actual pass, fail and unable CLI checks](docs/assets/terminal-demo.gif)

[Actual commands, timings and synthetic input hashes](docs/demo.md). This is a
15-second edited transcript, not a real-time screen recording or engine acceptance.

![Example static contract report card](docs/assets/report-card.svg)

This is a static handoff gate. A pass means the supported checks satisfy the
chosen contract. It does not establish engine import, visual quality, GPU
performance, collision, LOD or manufacturing acceptance.

## Install and run

```sh
python -m pip install .
python -B -m gltf_shipgate check examples/ribbed-bracket.glb --contract examples/ribbed-bracket.contract.json
python -B -m gltf_shipgate check examples/synthetic-box.glb --contract examples/box.contract.json --out new-report
python -B -m gltf_shipgate check examples/synthetic-floating.glb --contract examples/box.contract.json --repair-plan
python -B examples/run_webgpu_demo.py --out new-webgpu-demo
```

The installed `gltf-shipgate` command is equivalent to `python -m gltf_shipgate`.
Run `--help` or `--version` without an asset. The contract is required; there is
no implicit engine preset. Installation needs a build backend; asset inspection
and tests use the Python standard library only.

| Exit | JSON status | Meaning |
| --- | --- | --- |
| 0 | `pass` | All supported, explicit checks passed |
| 1 | `fail` | Measurement completed; at least one contract check failed |
| 2 | `unable` | Invalid/unsupported/unreadable input, invalid contract, unsafe path or output failure; no supported pass established |

Stdout is deterministic JSON for all three outcomes; `exit_code` agrees with
the process exit. Unable results withhold measurements and checks. `--out`
creates `report.json`, `report.md` and `report-card.svg` in a **new** directory.
Existing files, nonempty directories and empty directories are refused. The
parent must already exist. No asset is rewritten. If storage fails during
writing, a partial new directory may remain; choose a new output path on retry.

### Machine-readable repair plan (`--repair-plan`)

Pass `--repair-plan` to include a deterministic `repair_plan` object in stdout
JSON (and write `repair-plan.json` when `--out` is also specified) without
modifying the input GLB. Passing models emit `needs_repair: false` and
`actions: []`; `unable` results withhold the plan (`null`). Failed checks emit
ordered, exact numeric actions (`uniform_scale`, `non_uniform_scale`,
`translate_y`, `translate_xz`, `decimate_mesh`, `merge_primitives`,
`downscale_textures`, `reduce_file_size`) plus opt-in WebGPU readiness actions
(`compress_ktx2`, `compress_meshopt`, `assign_pbr_materials`,
`dedupe_materials`, `flatten_empty_nodes`) for automated or AI-assisted repair
loops:

```json
{
  "schema_version": "1.0",
  "needs_repair": true,
  "actions": [
    {
      "id": "translate-y",
      "check": "ground_min_y_m",
      "severity": "error",
      "target": "scene_root",
      "operation": "translate_y",
      "parameters": {
        "delta_y": -0.2,
        "measured_min_y_m": 0.2,
        "target_min_y_m": 0.0
      },
      "rationale": "World min Y (0.2 m) is outside [-1e-06, 1e-06] m; translate scene along Y by -0.2 m."
    }
  ]
}
```

## Contract schema 1

```json
{
  "schema_version": 1,
  "dimensions_m": {"expected": [1, 2, 3], "tolerance": 0.000001},
  "ground_min_y_m": {"min": -0.000001, "max": 0.000001},
  "origin_to_center_m": {
    "min": [-0.000001, 0.999999, -0.000001],
    "max": [0.000001, 1.000001, 0.000001]
  },
  "budgets": {
    "max_triangles": 12,
    "max_draw_calls": 1,
    "max_texture_dimension": 8,
    "max_texture_vram_bytes": 171,
    "max_file_bytes": 100000
  }
}
```

All core fields are required; `webgpu_readiness` is optional (when omitted,
contracts behave identically to `0.1.x`). Unknown keys, duplicate JSON keys,
booleans used as numbers, NaN/infinity and reversed ranges are refused. A
contract is UTF-8 without BOM and at most 64 KiB. Expected dimensions are
positive finite numbers; tolerance is finite and nonnegative. Budget values are
integers from 0 to 9,007,199,254,740,991. No collider, LOD or lighting fields
are implemented.

### Opt-in `webgpu_readiness` block (v0.2.0)

Add an optional `"webgpu_readiness"` object (any subset of the keys below) to
gate AI-generated or WebGPU/TSL assets statically without a browser or GPU
runtime. See [examples/webgpu-ready.contract.json](examples/webgpu-ready.contract.json).

| Key | Type | Static check & emitted `--repair-plan` action |
| --- | --- | --- |
| `require_texture_compression` | `bool` | Fails if any embedded image uses uncompressed PNG/JPEG without `KHR_texture_basisu` (KTX2) or `EXT_texture_webp` (WebP) coverage -> `compress_ktx2` (`gltf-transform etc1s` / `uastc` hint) |
| `max_texture_dimension_px` | `int >= 0` | Probes PNG (`IHDR`), JPEG (`SOF`), WebP (`VP8`/`VP8L`/`VP8X`), and KTX2 headers in stdlib Python; fails if max width or height exceeds limit -> `downscale_textures` |
| `require_geometry_compression` | `bool` | Fails if neither `EXT_meshopt_compression` nor `KHR_draco_mesh_compression` is declared in `extensionsUsed` -> `compress_meshopt` (`gltf-transform meshopt` hint) |
| `require_pbr_materials` | `bool` | Fails if any primitive lacks a valid material index or any material lacks a valid `pbrMetallicRoughness` definition or valid texture/image references -> `assign_pbr_materials` |
| `max_duplicate_materials` | `int >= 0` | Canonicalizes glTF 2.0 PBR materials (ignoring `name`/`extras`, normalizing defaults) to detect redundant WebGPU PSO state switches -> `dedupe_materials` (with duplicate group indices) |
| `max_empty_nodes` | `int >= 0` | Counts transform-only nodes lacking `mesh`, `camera`, `skin`, or light extensions -> `flatten_empty_nodes` |
| `max_empty_node_ratio` | `float [0..1]` | Enforces ceiling on `empty_node_count / total_nodes` -> `flatten_empty_nodes` |
| `max_node_depth` | `int >= 0` | Maximum selected-scene hierarchy depth (`0` = empty scene, `1` = flat root nodes) -> `flatten_empty_nodes` |

When `webgpu_readiness` is enabled, the static allowlist expands to
`KHR_materials_unlit`, `KHR_texture_basisu`, `EXT_texture_webp`,
`EXT_meshopt_compression`, `KHR_draco_mesh_compression`,
`KHR_mesh_quantization`, and `KHR_lights_punctual` (unknown extensions,
animations, skins, morph targets, and external URIs remain refused with exit
`2`). When geometry payloads are compressed or quantized, world bounds derive
from glTF 2.0 `POSITION` accessor `min`/`max` corners transformed by node world
matrices and record `"bounds_basis": "accessor_min_max"` in the report.

| Field | Measured basis and comparison |
| --- | --- |
| `dimensions_m` | Selected-scene world AABB spans in **glTF metres, X/Y/Z, Y up**; each absolute error must be ≤ tolerance |
| `ground_min_y_m` | World minimum Y must lie in the inclusive `[min,max]` interval |
| `origin_to_center_m` | Vector from scene world origin `(0,0,0)` to world AABB centre; each component must lie in its inclusive range |
| `max_triangles` | Expanded triangle count in the selected scene, including repeated mesh instances |
| `max_draw_calls` | Estimated one draw call per selected-scene primitive instance; runtime batching/visibility can differ |
| `max_texture_dimension` | Largest width or height among **all declared embedded images**, including unused images |
| `max_texture_vram_bytes` | Sum of PolyBudget's per-image byte estimates using the PNG/JPEG bit-depth basis below |
| `max_file_bytes` | GLB file length in bytes |

For each PNG/JPEG image, the estimate is
`int(round(width * height * B * (4.0 / 3.0)))`, then these per-image integers
are summed. **B=8.0 bytes/pixel for 16-bit PNG** (RGBA16); **B=4.0 for other
PNG/JPEG** (RGBA8). The `4.0 / 3.0` factor estimates the mip chain; Python
`round` takes the nearest integer, with ties to even. A 4×8 image therefore
estimates 171 bytes at 8-bit PNG and 341 bytes at 16-bit PNG; two declared
images estimate 342 and 682 bytes respectively. These are header-based
estimates, not measured GPU allocations.

The origin/AABB-centre convention is this contract's explicit **Pivot policy**.
It does not infer an author's node pivot, move geometry, rebase an origin or
decide that every off-centre asset is wrong. Material count is informational;
missing roughness or normal textures are not failures by themselves.

## Reused parsers and supported profile

Fixed MIT source copies of [MeshLint](https://github.com/LeeJUNhao791/mesh-lint)
and [PolyBudget](https://github.com/LeeJUNhao791/polybudget) are included in the
wheel. There are no sibling-checkout imports, `sys.path` additions, decoder
downloads or shell calls during inspection. Exact revisions and SHA-256 hashes
are in [the source manifest](docs/source-manifest.json); all original notices
are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

- GLB 2.0, one embedded BIN buffer, selected scene, static triangle lists/strips/
  fans; float32 POSITIONs, unsigned indices, supported sparse accessors,
  column-major affine matrices and nested TRS transforms.
- Separate nodes may instance the same mesh; bounds and counts expand them.
  Before either parser runs, a linear bounded-JSON preflight validates **all**
  nodes as disjoint strict trees: valid child indices, no repeated children,
  at most one parent and no cycles, including inactive nodes. The same root
  may still appear in different scenes. See the safety finding in
  [the combination proof](docs/combination-proof.md#node-forest-safety-follow-up).
- Embedded PNG/JPEG image headers and base64 image data URIs. Images are not
  fully decoded. Header acceptance is not proof of a complete image payload.
- Without `webgpu_readiness`, only `KHR_materials_unlit` is allowed in extension
  declarations and only PNG/JPEG image headers are accepted; unknown extensions,
  compressed geometry, and KTX2/WebP cannot silently claim supported readiness.
  When a contract explicitly opts into `webgpu_readiness`, KTX2 (`KHR_texture_basisu`),
  WebP (`EXT_texture_webp`), `EXT_meshopt_compression`, `KHR_draco_mesh_compression`,
  `KHR_mesh_quantization`, and `KHR_lights_punctual` are supported statically.
- No animation, skinning, morph targets, GPU instancing, external resources or
  `.gltf` JSON in this version. Unknown extensions always return exit `2`.
- MeshLint's limits remain: 64 MiB GLB, 1,000,000 expanded triangles and
  3,000,000 expanded vertices. Unsupported or parser-disagreement results are 2.

No network requests occur while inspecting an asset. External image/buffer URIs
are refused; input/output paths reject symlinks, Windows reparse points and
reparse ancestors. Reports contain hashes and numeric policy/measurements, not
host paths, filenames or arbitrary asset metadata. This is a bounded static
profile, not a full glTF schema validator or a defence against every adversarial
filesystem race.

## Examples and provenance

| Asset / contract | Expected exit | What it proves |
| --- | --- | --- |
| `ribbed-bracket.glb` / `ribbed-bracket.contract.json` | 0 | Existing real OpenCascade CAD export, unchanged bytes; explicit known metre/Y-up size and corner-origin policy |
| `synthetic-box.glb` / `box.contract.json` | 0 | Synthetic 1 × 2 × 3 m box, no runtime claim |
| `synthetic-box.glb` / `1000x-mismatch.contract.json` | 1 | All three explicit dimensions differ by 1000× |
| `synthetic-floating.glb` / `box.contract.json` | 1 | Synthetic +0.2 m Y displacement violates ground/origin policy |
| `synthetic-box.glb` / `over-budget.contract.json` | 1 | Explicit triangle ceiling violation |
| `synthetic-unsupported.glb` / `box.contract.json` | 2 | Deliberately unsupported Draco declaration control; not a claimed real compressed/decoded model |
| `run_webgpu_demo.py` / `webgpu-ready.contract.json` | 1 -> 0 | Offline synthetic bloated AI-like GLB (PNG + 22 empty nodes + 3 duplicate materials + no mesh compression -> 4-action repair plan) vs compliant KTX2+Meshopt GLB (exit `0`) |

Paths above are under `examples/`. [Example provenance](examples/provenance.json)
records every retained input hash. The CAD export is not AI-generated, a new CAD
regeneration, a hardware measurement or upstream adoption. CAD X/Y/Z is
57/29/35 mm; its converted **GLB** X/Y/Z is **0.057/0.035/0.029 m**. Its corner
origin is deliberately permitted by its contract. No model repair took place.

The initial [combination proof](docs/combination-proof.md) explains why MeshLint's
default off-centre finding and PolyBudget's resource pass differ, and why one
explicit policy/report is useful without replacing either parser.

## Stdio MCP Server (`shipgate-mcp`)

AI 3D modeling agents (such as `sculta`, Blender MCP, Claude Code, or Cursor) can invoke `gltf-shipgate` and `glstage-diff` over line-delimited JSON-RPC 2.0 stdio without mutating assets:

```sh
python -B -m gltf_shipgate.mcp_server
# or after pip install:
shipgate-mcp
```

Exposed strictly read-only tools:

- `shipgate_audit_and_plan(asset_path, contract_path, include_repair_plan=True)`: returns static geometry, budget, and optional `webgpu_readiness` checks plus deterministic `--repair-plan` actions (including `compress_ktx2`, `compress_meshopt`, `dedupe_materials`, `flatten_empty_nodes`).
- `glstage_render_diff(before_report_dir, after_report_dir)`: runs `glstage-diff` in an isolated temporary directory and returns structured 7-view diff JSON and `pr-comment.md` (returning `status: "unable"` if `glstage-diff` is not installed).

## Verification

The independent [released glstage runtime preview gate](docs/glstage-ci.md)
checks the maintained real CAD example on pull requests and retains reports even
on failure. Its expected negative controls are separate from the real asset gate.

```sh
python -B -m unittest discover -s tests -v
python -B examples/run_webgpu_demo.py --out new-webgpu-demo
python -B -m examples.generate new-example-directory
python -B scripts/validate.py --python312 /path/to/python3.12 --python313 /path/to/python3.13 --evidence /path/to/new-evidence-directory
```

The last command records argv, working directories, exits, durations, complete
stdout/stderr, before/after input hashes, wheel/sdist hashes, installed module
identity, and isolated wheel CLI outcomes outside the checkout. It installs
fixed build-only dependencies in its dedicated evidence environment. It never
uses the network for an asset check. Do not commit those local environments or
machine-path logs. See [validation results](docs/validation.md) and the
[implementation plan](docs/implementation-plan.md).

Local Windows verification covered Python 3.12 and 3.13. [Hosted CI](https://github.com/LeeJUNhao791/gltf-shipgate/actions/runs/47843322701)
passed all three Ubuntu Python 3.11/3.12/3.13 jobs: 22 tests, distribution
builds and an isolated installed-wheel check of the real CAD example.
Hosted Windows CI and engine import were not run. No local trusted Godot was
found on PATH; no 60-fps or GPU-memory guarantee is made.

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md),
[CHANGELOG.md](CHANGELOG.md) and [LICENSE](LICENSE).
