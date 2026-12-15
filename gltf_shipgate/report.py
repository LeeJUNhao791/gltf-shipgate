"""Deterministic, path-free JSON, Markdown and static SVG reports."""

import json

from . import __version__


LIMITATIONS = [
    "Static embedded GLB 2.0 only; no animation, skin, morph, compressed geometry or external resources.",
    "Metres, world X/Y/Z, Y up; pivot policy is scene-origin to world-AABB-centre, not an inferred author pivot.",
    "Draw calls estimate one per selected-scene primitive instance; runtime batching and visibility can differ.",
    "Texture memory sums per-image int(round(width * height * B * (4.0 / 3.0))) (mip-chain estimate): B=8 bytes/pixel for 16-bit PNG; B=4 for other PNG/JPEG; not measured GPU usage.",
    "Image headers are probed without full pixel decode; this is not complete glTF or image-format validation.",
    "No engine import, GPU, collision, LOD, lighting, visual quality or manufacturing acceptance is implied.",
]

WEBGPU_LIMITATION = (
    "Opt-in WebGPU/TSL readiness checks inspect GLB JSON, scene graph, and image headers statically; "
    "no browser, WebGPU adapter, WGSL shader compilation, or frame-time benchmark is executed."
)
ACCESSOR_BOUNDS_LIMITATION = (
    "Compressed or quantized geometry bounds are derived from glTF 2.0 POSITION accessor min/max corners "
    "transformed by node world matrices without decoding compressed vertex payloads."
)


def base_report():
    return {"schema_version": 1, "tool": "gltf-shipgate", "tool_version": __version__,
            "status": "unable", "exit_code": 2, "asset_sha256": None, "contract_sha256": None,
            "frame": {"unit": "m", "up": "Y", "space": "selected-scene world"},
            "contract": None, "measurements": None, "checks": [], "errors": [],
            "limitations": list(LIMITATIONS)}


def apply_report_limitations(report):
    measurements = report.get("measurements")
    if isinstance(measurements, dict) and "webgpu_readiness" in measurements:
        wg = measurements["webgpu_readiness"]
        if WEBGPU_LIMITATION not in report["limitations"]:
            report["limitations"].append(WEBGPU_LIMITATION)
        if wg.get("bounds_basis") == "accessor_min_max" and ACCESSOR_BOUNDS_LIMITATION not in report["limitations"]:
            report["limitations"].append(ACCESSOR_BOUNDS_LIMITATION)


def render_json(report):
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"


def render_markdown(report):
    lines = ["# gltf-shipgate: " + report["status"].upper(), "",
             f"Exit code: **{report['exit_code']}**. Static GLB contract checks in metres, Y up.", ""]
    if report["checks"]:
        lines += ["| Check | Measured | Expected | Basis | Result |", "| --- | --- | --- | --- | --- |"]
        for check in report["checks"]:
            lines.append("| " + " | ".join(str(check[k]) if k != "expected" else json.dumps(check[k], sort_keys=True)
                                           for k in ("id", "measured", "expected", "kind", "status")) + " |")
        measurements = report.get("measurements")
        if isinstance(measurements, dict) and "webgpu_readiness" in measurements:
            wg = measurements["webgpu_readiness"]
            tex = wg["textures"]
            geom = wg["geometry"]
            mats = wg["materials"]
            sg = wg["scene_graph"]
            exts = ", ".join(geom["compression_extensions"]) if geom["compression_extensions"] else "none"
            lines += [
                "",
                "## WebGPU / TSL Readiness",
                "",
                f"- Textures: {tex['compressed_image_count']}/{tex['image_count']} compressed/covered (max {tex['max_texture_dimension_px']} px)",
                f"- Geometry compression: {exts} (bounds basis: {wg['bounds_basis']})",
                f"- PBR materials: {mats['material_count']} total, valid={mats['pbr_materials_valid']}, duplicates={mats['duplicate_material_count']}",
                f"- Scene graph: {sg['empty_node_count']}/{sg['total_nodes']} empty nodes (ratio {sg['empty_node_ratio']}), max depth {sg['max_node_depth']}",
            ]
    else:
        lines += ["Measurements withheld; no supported pass was established.", ""]
    for error in report["errors"]:
        lines.append(f"{error['code']}: {error['message']}")
    lines += ["", "Asset SHA-256: `" + str(report["asset_sha256"]) + "`",
              "Contract SHA-256: `" + str(report["contract_sha256"]) + "`", "", "Limits:", ""]
    lines += ["- " + limit for limit in report["limitations"]]
    return "\n".join(lines) + "\n"


def render_svg(report):
    status = report["status"].upper()
    color = {"PASS": "#55d6a0", "FAIL": "#ffb454", "UNABLE": "#c3c8d4"}[status]
    passed = sum(c["status"] == "pass" for c in report["checks"])
    total = len(report["checks"])
    has_wg = isinstance(report.get("measurements"), dict) and "webgpu_readiness" in report["measurements"]
    height = 298 if has_wg else 270
    footer_y = 270 if has_wg else 242
    if report["measurements"]:
        resources = report["measurements"]["resources"]
        rows = [f"{passed}/{total} explicit checks passed",
                f"Triangles: {resources['triangles']} | Draw calls (estimate): {resources['draw_calls_estimate']}",
                f"Texture memory (estimate): {resources['texture_vram_bytes_estimate']} bytes"]
        if has_wg:
            wg = report["measurements"]["webgpu_readiness"]
            wg_checks = [c for c in report["checks"] if c["id"].startswith("webgpu_readiness.")]
            wg_passed = sum(c["status"] == "pass" for c in wg_checks)
            sg = wg["scene_graph"]
            mats = wg["materials"]
            rows.append(
                f"WebGPU: {wg_passed}/{len(wg_checks)} | Empty nodes: {sg['empty_node_count']}/{sg['total_nodes']} | Dup mats: {mats['duplicate_material_count']}"
            )
    else:
        rows = ["No supported pass established", "Measurements withheld", report["errors"][0]["code"]]
    text = "".join(f'<text x="28" y="{142 + i*29}" class="body">{row}</text>' for i, row in enumerate(rows))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="{height}" viewBox="0 0 640 {height}" role="img" aria-labelledby="title desc">'
            f'<title id="title">gltf-shipgate {status}</title><desc id="desc">Static explicit GLB contract report. Not engine acceptance.</desc>'
            '<style>.body{font:16px monospace;fill:#dbe1ec}.label{font:18px sans-serif;fill:#b7c1d4}</style>'
            f'<rect width="640" height="{height}" rx="18" fill="#111a29"/>'
            '<text x="28" y="40" class="label">gltf-shipgate / static asset contract</text>'
            f'<text x="28" y="101" fill="{color}" font-family="sans-serif" font-size="44" font-weight="700">{status}</text>'
            f'{text}<text x="28" y="{footer_y}" class="label">Metres / Y up / scene origin to AABB centre</text></svg>\n')
