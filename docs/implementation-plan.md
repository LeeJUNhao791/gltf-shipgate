# gltf-shipgate implementation plan

> Execute inline under the approved independent project ownership. Do not create sub-agents or modify sibling repositories.

**Goal:** A self-contained Python 3.11+ static GLB contract gate with reproducible 0/1/2 outcomes.

**Architecture:** Vendor fixed MIT source modules from MeshLint and PolyBudget without changes. A small adapter first validates the complete node forest, then measures the supported intersection; a strict numeric contract evaluates dimensions, scene-origin/AABB-center placement, grounding and resource limits. No second geometry decoder or runtime engine adapter.

**Tech stack:** Python standard library; setuptools for wheel/sdist builds only.

## Approved assumptions and tradeoffs

- Only static, embedded, uncompressed triangle GLB 2.0 is supported. Reused geometry support includes indexed/non-indexed lists, strips/fans, sparse POSITIONs, TRS/matrix and repeated mesh instances. Unsupported or invalid input is an unable result, never a pass.
- glTF coordinates are metres, X/Y/Z with Y up. MeshLint's internal millimetres are converted back to metres. CAD Z-up dimensions are never silently substituted.
- Pivot policy means the vector from scene world origin to the world AABB centre. It does not infer an author's arbitrary node pivot. Ground policy is a permitted interval for world minimum Y.
- Counts cover selected-scene triangle/primitive instances. Texture budgets cover every declared embedded image; memory and draw calls are estimates, not runtime measurements.
- Contract is mandatory, finite and closed: no implicit readiness preset or engine certification.

## File responsibilities

| Files | Responsibility |
| --- | --- |
| `tests/fixtures.py`, `tests/test_gate.py` | Independent synthetic GLB construction, actual CLI assertions, invalid/unsupported/security and immutability cases |
| `gltf_shipgate/_vendor/` | Fixed source copies and original MIT notices |
| `gltf_shipgate/contract.py` | Closed numeric JSON contract and comparisons |
| `gltf_shipgate/adapter.py` | Reused parsers, supported-intersection check, metre measurements |
| `gltf_shipgate/cli.py`, `__main__.py` | Deterministic 0/1/2 JSON and create-only output |
| `gltf_shipgate/report.py` | Deterministic Markdown and SVG card |
| `examples/` | Clearly labelled synthetic controls and retained real CAD export |
| `docs/combination-proof.md`, `docs/source-manifest.json` | Combination result, exact source hashes/revisions and provenance |
| `scripts/validate.py` | Repeatable dual-interpreter, packaging, fresh-install/outside-workspace evidence |
| `pyproject.toml`, repository community files | Distributable metadata, licence, documented limits and CI configuration |

## Execution and checks

- [x] Record combination proof before implementing: execute MeshLint and PolyBudget against the retained ribbed bracket. Expect 1 (default corner-origin Pivot policy) and 0 (resource budget), respectively; compare the 1,044 triangles and 12 scene primitives. Freeze exact HEADs, source hashes and MIT texts.
- [x] Write the real subprocess tests first. Run `python -B -m unittest discover -s tests -v`; retain RED stdout/stderr, argv, cwd, exit and duration outside Git. Expected missing-feature failures include `assertEqual(code, 0)` for the valid contract.
- [x] Vendor exact fixed parser modules, implement contract/adapter/CLI/report. Run the identical command and retain GREEN evidence. Required assertions cover pass, 1000x mismatch, floating origin placement, every resource budget, malformed contracts/GLBs, unsupported animation/compression, nested transforms, shared meshes, no network/host paths, deterministic output and create-only writes.
- [x] Retain the CAD GLB and explicit metre/Y-up contract with provenance hashes. Generate clearly synthetic positive/negative/unsupported examples without overwriting existing files. Exercise CLI exits 0/1/2 and verify stdout equals saved JSON.
- [x] Run the complete suite on Python 3.12 and 3.13. Build wheel/sdist in the dedicated E: environment, install wheel in fresh E: environments and run from outside the repository. Assert installed module identity is inside site-packages, collect input before/after hashes and preserve exact commands/results.
- [ ] Inspect SVG numerically and visually; verify `git diff --check`, wheel contents, notices, documentation and source-copy hashes. Commit explicit deliverable paths only. CI configuration is not evidence of hosted CI execution.

## Completion boundary

No engine, GPU, timing, real AI generation, manufacturing or upstream adoption claims. No network access while inspecting an asset. No automatic fixes, collider generation, lighting detection, LOD convention or MCP in v1. A Godot import check is optional only if a trusted installation is already available; it was not found on PATH during initial inspection.
