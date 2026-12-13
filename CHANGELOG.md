# Changelog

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
