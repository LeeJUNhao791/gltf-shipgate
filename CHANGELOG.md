# Changelog

## 0.2.0 — 2026-12-15

- Add opt-in WebGPU / TSL & AI-3D pipeline readiness inspection (`gltf_shipgate/webgpu.py`) using Python 3.11+ standard library only (100% offline, never modifies input GLBs). Existing contracts without `webgpu_readiness` remain 100% backward compatible.
- Extend schema version 1 contracts with an optional `webgpu_readiness` block supporting `require_texture_compression`, `max_texture_dimension_px`, `require_geometry_compression`, `require_pbr_materials`, `max_duplicate_materials`, `max_empty_nodes`, `max_empty_node_ratio`, and `max_node_depth`.
- Add pure-stdlib embedded image header probing for PNG (`IHDR`), JPEG (`SOF`), WebP (`VP8`, `VP8L`, `VP8X`), and KTX2 (magic/width/height), plus canonical PBR material deduplication, scene-graph empty-node/depth inspection, and `POSITION` accessor `min`/`max` world-bounds fallback for compressed/quantized geometry when `webgpu_readiness` is enabled.
- Emit structured `webgpu_readiness` measurements and checks in JSON, Markdown (`report.md`), and SVG (`report-card.svg`) reports, and extend `--repair-plan` and `shipgate-mcp` with deterministic WebGPU repair actions (`compress_ktx2`, `compress_meshopt`, `dedupe_materials`, `flatten_empty_nodes`, `assign_pbr_materials`).
- Add `examples/webgpu-ready.contract.json`, `examples/run_webgpu_demo.py`, real offline transcript (`docs/assets/webgpu-readiness-transcript.txt`), 15-second edited demo GIF (`docs/assets/webgpu-readiness-demo.gif`), 15 new unit/CLI/MCP tests (`tests/test_webgpu_readiness.py` and `tests/test_mcp_server.py`), and synchronized bilingual documentation (`README.md`, `README.zh-CN.md`).

## 0.1.0a4 — 2026-12-13

- Add a strictly read-only, zero-dependency stdio JSON-RPC 2.0 MCP server (`gltf_shipgate/mcp_server.py`, console entry point `shipgate-mcp`) exposing `shipgate_audit_and_plan` and `glstage_render_diff`, with subprocess contract tests and real sibling `glstage-diff` end-to-end integration test coverage in `tests/test_mcp_server.py` plus bilingual README usage docs. Existing CLI, `--repair-plan`, and exit-code contracts remain unchanged.

## 0.1.0a3 — 2026-12-12

- Add deterministic, read-only `--repair-plan` output (`gltf_shipgate/repair_plan.py`) to `gltf_shipgate check`, emitting ordered numeric repair actions (`schema_version: "1.0"`) in stdout JSON and `repair-plan.json` under `--out` without modifying input GLB files.
- Add offline `--repair-plan` verification and artifact upload to `.github/workflows/ci.yml`, plus an end-to-end closed-loop example and `glstage-diff` PR workflow template under `examples/repair-loop/` (`run-repair-loop.py`, `pr-gate.yml.example`, `README.md`) with unit test coverage in `tests/test_repair_loop.py`.
- Integrate an independent `glstage 0.1.0-preview.1` runtime preview CI gate for the maintained real CAD example (`examples/ribbed-bracket.glb`) and expected negative controls via `.github/workflows/glstage.yml` and `.github/glstage/`, with reproduction and evidence docs in `docs/glstage-ci.md` and `docs/glstage-ci.zh-CN.md`.
- Remove the stale `candidate` / `候选` suffix from the `0.1.0a2` release label in `README.md` and `README.zh-CN.md`.

## 0.1.0a2 — 2026-12-08

- Reject invalid, repeated or non-root node references in every scene before invoking the fixed parsers, including scenes not selected for measurement. Reusing a valid root across separate scenes remains supported.
- Add homepage CI/release/license links and an edited three-outcome CLI transcript with actual timings and unchanged synthetic input hashes.

## 0.1.0a1 — 2026-12-07

- Initial static GLB contract CLI: explicit dimensions, grounding, scene-origin/AABB-centre placement and resource ceilings.
- Fixed MIT MeshLint/PolyBudget parsers; self-contained wheel, deterministic JSON/Markdown/SVG and create-only reports.
- Clarified the existing 16-bit PNG 8-byte/pixel estimate, other PNG/JPEG 4-byte/pixel basis and per-image rounding; numeric behavior is unchanged.
- Labelled synthetic controls, unchanged real CAD export, source/license manifest and reproducible local validation.
- No engine/GPU acceptance, decoder, automatic repair, collider/LOD convention or MCP adapter.
