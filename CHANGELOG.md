# Changelog

## 0.1.0a2 — 2026-12-08

- Reject invalid, repeated or non-root node references in every scene before invoking the fixed parsers, including scenes not selected for measurement. Reusing a valid root across separate scenes remains supported.
- Add homepage CI/release/license links and an edited three-outcome CLI transcript with actual timings and unchanged synthetic input hashes.

## 0.1.0a1 — 2026-12-07

- Initial static GLB contract CLI: explicit dimensions, grounding, scene-origin/AABB-centre placement and resource ceilings.
- Fixed MIT MeshLint/PolyBudget parsers; self-contained wheel, deterministic JSON/Markdown/SVG and create-only reports.
- Clarified the existing 16-bit PNG 8-byte/pixel estimate, other PNG/JPEG 4-byte/pixel basis and per-image rounding; numeric behavior is unchanged.
- Labelled synthetic controls, unchanged real CAD export, source/license manifest and reproducible local validation.
- No engine/GPU acceptance, decoder, automatic repair, collider/LOD convention or MCP adapter.
