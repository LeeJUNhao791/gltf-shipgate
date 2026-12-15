"""Deterministic, read-only repair plan generation from failed contract checks."""

import math


def _clean_float(value):
    if not math.isfinite(value):
        return 0.0
    rounded = round(float(value), 9)
    return 0.0 if abs(rounded) < 1e-12 else rounded


def build_repair_plan(measurements, contract, checks):
    """Build a deterministic machine-readable repair plan from check results."""
    failed = {c["id"] for c in checks if c["status"] == "fail"}
    if not failed:
        return {"schema_version": "1.0", "needs_repair": False, "actions": []}

    actions = []
    scale_xyz = [1.0, 1.0, 1.0]

    # 1. Scale / dimensions mismatch
    if any(f"dimensions_m.{axis}" in failed for axis in "xyz"):
        measured_dims = list(measurements["dimensions_m"])
        expected_dims = list(contract["dimensions_m"]["expected"])
        tol = contract["dimensions_m"]["tolerance"]
        if all(m > 0 for m in measured_dims):
            ratios = [e / m for m, e in zip(measured_dims, expected_dims)]
            mean_ratio = _clean_float(sum(ratios) / 3.0)
            if mean_ratio > 0 and all(abs(m * mean_ratio - e) <= tol for m, e in zip(measured_dims, expected_dims)):
                scale_xyz = [mean_ratio, mean_ratio, mean_ratio]
                actions.append({
                    "id": "uniform-scale",
                    "check": "dimensions_m",
                    "severity": "error",
                    "target": "scene_root",
                    "operation": "uniform_scale",
                    "parameters": {
                        "scale_factor": mean_ratio,
                        "measured_dimensions_m": [_clean_float(v) for v in measured_dims],
                        "expected_dimensions_m": [_clean_float(v) for v in expected_dims],
                    },
                    "rationale": (
                        f"World AABB dimensions {[_clean_float(v) for v in measured_dims]} m differ from "
                        f"expected {[_clean_float(v) for v in expected_dims]} m; apply uniform scale factor {mean_ratio}."
                    ),
                })
            else:
                sx, sy, sz = (_clean_float(r) for r in ratios)
                scale_xyz = [sx, sy, sz]
                actions.append({
                    "id": "non-uniform-scale",
                    "check": "dimensions_m",
                    "severity": "error",
                    "target": "scene_root",
                    "operation": "non_uniform_scale",
                    "parameters": {
                        "scale_x": sx,
                        "scale_y": sy,
                        "scale_z": sz,
                        "measured_dimensions_m": [_clean_float(v) for v in measured_dims],
                        "expected_dimensions_m": [_clean_float(v) for v in expected_dims],
                    },
                    "rationale": (
                        f"World AABB dimensions {[_clean_float(v) for v in measured_dims]} m require "
                        f"per-axis scaling ({sx}, {sy}, {sz}) to match {[_clean_float(v) for v in expected_dims]} m."
                    ),
                })
        else:
            sx, sy, sz = (_clean_float(e / m) if m > 0 else 1.0 for m, e in zip(measured_dims, expected_dims))
            scale_xyz = [sx, sy, sz]
            actions.append({
                "id": "non-uniform-scale",
                "check": "dimensions_m",
                "severity": "error",
                "target": "scene_root",
                "operation": "non_uniform_scale",
                "parameters": {
                    "scale_x": sx,
                    "scale_y": sy,
                    "scale_z": sz,
                    "measured_dimensions_m": [_clean_float(v) for v in measured_dims],
                    "expected_dimensions_m": [_clean_float(v) for v in expected_dims],
                },
                "rationale": "One or more measured AABB axes are zero; adjust geometry extent to match expected dimensions.",
            })

    # 2. Grounding (Y-min) offset
    applied_delta_y = 0.0
    ground = contract["ground_min_y_m"]
    post_min_y = measurements["ground_min_y_m"] * scale_xyz[1]
    if "ground_min_y_m" in failed and not (ground["min"] <= post_min_y <= ground["max"]):
        target_min_y = _clean_float((ground["min"] + ground["max"]) / 2.0)
        delta_y = _clean_float(target_min_y - post_min_y)
        applied_delta_y = delta_y
        actions.append({
            "id": "translate-y",
            "check": "ground_min_y_m",
            "severity": "error",
            "target": "scene_root",
            "operation": "translate_y",
            "parameters": {
                "delta_y": delta_y,
                "measured_min_y_m": _clean_float(measurements["ground_min_y_m"]),
                "target_min_y_m": target_min_y,
            },
            "rationale": (
                f"World min Y ({_clean_float(measurements['ground_min_y_m'])} m) is outside "
                f"[{ground['min']}, {ground['max']}] m; translate scene along Y by {delta_y} m."
            ),
        })

    # 3. Origin to AABB-centre offset (XZ, and Y if not already resolved by grounding)
    origin = contract["origin_to_center_m"]
    measured_center = measurements["origin_to_center_m"]
    post_center = [
        measured_center[0] * scale_xyz[0],
        measured_center[1] * scale_xyz[1] + applied_delta_y,
        measured_center[2] * scale_xyz[2],
    ]
    if "origin_to_center_m.x" in failed or "origin_to_center_m.z" in failed:
        x_bad = not (origin["min"][0] <= post_center[0] <= origin["max"][0])
        z_bad = not (origin["min"][2] <= post_center[2] <= origin["max"][2])
        target_x = _clean_float((origin["min"][0] + origin["max"][0]) / 2.0) if x_bad else _clean_float(post_center[0])
        target_z = _clean_float((origin["min"][2] + origin["max"][2]) / 2.0) if z_bad else _clean_float(post_center[2])
        delta_x = _clean_float(target_x - post_center[0]) if x_bad else 0.0
        delta_z = _clean_float(target_z - post_center[2]) if z_bad else 0.0
        if delta_x != 0.0 or delta_z != 0.0:
            actions.append({
                "id": "translate-xz",
                "check": "origin_to_center_m",
                "severity": "error",
                "target": "scene_root",
                "operation": "translate_xz",
                "parameters": {
                    "delta_x": delta_x,
                    "delta_z": delta_z,
                    "measured_center_xz_m": [_clean_float(measured_center[0]), _clean_float(measured_center[2])],
                    "target_center_xz_m": [target_x, target_z],
                },
                "rationale": (
                    f"World AABB centre XZ ({_clean_float(measured_center[0])}, {_clean_float(measured_center[2])}) m "
                    f"is outside contract bounds; translate scene by delta_x={delta_x} m, delta_z={delta_z} m."
                ),
            })

    if ("origin_to_center_m.y" in failed
            and applied_delta_y == 0.0
            and not (origin["min"][1] <= post_center[1] <= origin["max"][1])):
        target_y = _clean_float((origin["min"][1] + origin["max"][1]) / 2.0)
        delta_y = _clean_float(target_y - post_center[1])
        actions.append({
            "id": "translate-y-origin",
            "check": "origin_to_center_m.y",
            "severity": "error",
            "target": "scene_root",
            "operation": "translate_y",
            "parameters": {
                "delta_y": delta_y,
                "measured_center_y_m": _clean_float(measured_center[1]),
                "target_center_y_m": target_y,
            },
            "rationale": (
                f"World AABB centre Y ({_clean_float(measured_center[1])} m) is outside "
                f"[{origin['min'][1]}, {origin['max'][1]}] m; translate scene along Y by {delta_y} m."
            ),
        })

    # 4. Resource budgets
    resources = measurements["resources"]
    budgets = contract["budgets"]

    if "max_triangles" in failed:
        measured_tris = resources["triangles"]
        limit = budgets["max_triangles"]
        ratio = _clean_float(limit / measured_tris) if measured_tris > 0 else 0.0
        actions.append({
            "id": "decimate-mesh",
            "check": "max_triangles",
            "severity": "error",
            "target": "meshes",
            "operation": "decimate_mesh",
            "parameters": {
                "measured_triangles": measured_tris,
                "target_max_triangles": limit,
                "target_ratio": ratio,
            },
            "rationale": (
                f"Expanded triangle count ({measured_tris}) exceeds contract ceiling ({limit}); "
                f"decimate mesh geometry to at most {limit} triangles (ratio {ratio})."
            ),
        })

    if "max_draw_calls" in failed:
        measured_dc = resources["draw_calls_estimate"]
        limit = budgets["max_draw_calls"]
        actions.append({
            "id": "merge-primitives",
            "check": "max_draw_calls",
            "severity": "error",
            "target": "meshes",
            "operation": "merge_primitives",
            "parameters": {
                "measured_draw_calls_estimate": measured_dc,
                "target_max_draw_calls": limit,
            },
            "rationale": (
                f"Estimated draw calls ({measured_dc}) exceed contract ceiling ({limit}); "
                f"merge primitives sharing materials to stay within {limit} draw calls."
            ),
        })

    if "max_texture_dimension" in failed or "max_texture_vram_bytes" in failed:
        vram_failed = "max_texture_vram_bytes" in failed
        dim_failed = "max_texture_dimension" in failed
        measured_dim = resources["max_texture_dimension"]
        limit_dim = budgets["max_texture_dimension"]
        measured_bytes = resources["texture_vram_bytes_estimate"]
        limit_bytes = budgets["max_texture_vram_bytes"]
        reasons = []
        if dim_failed:
            reasons.append(f"max texture dimension ({measured_dim} px > {limit_dim} px)")
        if vram_failed:
            reasons.append(f"estimated texture memory ({measured_bytes} bytes > {limit_bytes} bytes)")
        actions.append({
            "id": "downscale-textures",
            "check": "max_texture_vram_bytes" if vram_failed else "max_texture_dimension",
            "severity": "error",
            "target": "textures",
            "operation": "downscale_textures",
            "parameters": {
                "measured_max_texture_dimension": measured_dim,
                "target_max_texture_dimension": limit_dim,
                "measured_texture_bytes": measured_bytes,
                "target_max_texture_bytes": limit_bytes,
            },
            "rationale": (
                f"Embedded textures exceed {', '.join(reasons)}; downscale images to at most "
                f"{limit_dim} px and {limit_bytes} estimated bytes."
            ),
        })

    if "max_file_bytes" in failed:
        measured_bytes = resources["file_bytes"]
        limit_bytes = budgets["max_file_bytes"]
        excess = measured_bytes - limit_bytes
        actions.append({
            "id": "reduce-file-size",
            "check": "max_file_bytes",
            "severity": "error",
            "target": "asset",
            "operation": "reduce_file_size",
            "parameters": {
                "measured_file_bytes": measured_bytes,
                "target_max_file_bytes": limit_bytes,
                "excess_bytes": excess,
            },
            "rationale": (
                f"GLB file size ({measured_bytes} bytes) exceeds contract ceiling ({limit_bytes} bytes); "
                f"reduce geometry or embedded image payload by at least {excess} bytes."
            ),
        })

    # 5. WebGPU / TSL & AI-3D readiness checks (opt-in)
    wg_policy = contract.get("webgpu_readiness")
    wg = measurements.get("webgpu_readiness")
    if wg_policy and wg:
        textures = wg["textures"]
        geometry = wg["geometry"]
        materials = wg["materials"]
        scene_graph = wg["scene_graph"]

        if "webgpu_readiness.require_texture_compression" in failed:
            uncompressed_indices = list(textures["uncompressed_image_indices"])
            uncompressed_count = textures["uncompressed_image_count"]
            max_dim = textures["max_texture_dimension_px"]
            formats = sorted({
                img["detected_format"]
                for img in textures["images"]
                if img["index"] in uncompressed_indices
            })
            dims_summary = [
                {"image_index": img["index"], "format": img["detected_format"],
                 "width": img["width"], "height": img["height"]}
                for img in textures["images"]
                if img["index"] in uncompressed_indices
            ]
            actions.append({
                "id": "compress-ktx2",
                "check": "webgpu_readiness.require_texture_compression",
                "severity": "error",
                "target": "textures",
                "operation": "compress_ktx2",
                "parameters": {
                    "uncompressed_image_count": uncompressed_count,
                    "total_image_count": textures["image_count"],
                    "uncompressed_image_indices": uncompressed_indices,
                    "uncompressed_formats": formats,
                    "uncompressed_images": dims_summary,
                    "max_texture_dimension_px": max_dim,
                    "recommended_commands": [
                        "gltf-transform etc1s <input.glb> <output.glb>",
                        "gltf-transform uastc <input.glb> <output.glb>",
                    ],
                },
                "rationale": (
                    f"{uncompressed_count} of {textures['image_count']} embedded texture(s) use uncompressed "
                    f"format(s) {formats} (max dimension {max_dim} px) without KHR_texture_basisu/KTX2 or "
                    f"EXT_texture_webp coverage; transcode textures with `gltf-transform etc1s` (diffuse/color) "
                    f"or `gltf-transform uastc` (normal/ORM maps)."
                ),
            })

        if ("webgpu_readiness.max_texture_dimension_px" in failed
                and not any(a["operation"] == "downscale_textures" for a in actions)):
            measured_dim = textures["max_texture_dimension_px"]
            limit_dim = wg_policy["max_texture_dimension_px"]
            oversized = [
                img["index"]
                for img in textures["images"]
                if max(img["width"], img["height"]) > limit_dim
            ]
            actions.append({
                "id": "downscale-textures",
                "check": "webgpu_readiness.max_texture_dimension_px",
                "severity": "error",
                "target": "textures",
                "operation": "downscale_textures",
                "parameters": {
                    "measured_max_texture_dimension_px": measured_dim,
                    "target_max_texture_dimension_px": limit_dim,
                    "oversized_image_indices": oversized,
                    "recommended_command": f"gltf-transform resize --width {limit_dim} --height {limit_dim} <input.glb> <output.glb>",
                },
                "rationale": (
                    f"Embedded texture dimension ({measured_dim} px) exceeds WebGPU readiness limit "
                    f"({limit_dim} px) on image indices {oversized}; resize textures to at most {limit_dim} px."
                ),
            })

        if "webgpu_readiness.require_geometry_compression" in failed:
            actions.append({
                "id": "compress-meshopt",
                "check": "webgpu_readiness.require_geometry_compression",
                "severity": "error",
                "target": "meshes",
                "operation": "compress_meshopt",
                "parameters": {
                    "declared_extensions_used": list(wg["extensions_used"]),
                    "accepted_extensions": ["EXT_meshopt_compression", "KHR_draco_mesh_compression"],
                    "recommended_command": "gltf-transform meshopt <input.glb> <output.glb>",
                },
                "rationale": (
                    "Asset declares neither EXT_meshopt_compression nor KHR_draco_mesh_compression in "
                    "extensionsUsed; apply `gltf-transform meshopt` for fast WebGPU/WASM geometry streaming."
                ),
            })

        if "webgpu_readiness.require_pbr_materials" in failed:
            missing_cnt = materials["primitives_missing_material_count"]
            bad_pbr = list(materials["invalid_pbr_material_indices"])
            bad_tex = list(materials["invalid_texture_ref_material_indices"])
            actions.append({
                "id": "assign-pbr-materials",
                "check": "webgpu_readiness.require_pbr_materials",
                "severity": "error",
                "target": "materials",
                "operation": "assign_pbr_materials",
                "parameters": {
                    "primitives_missing_material_count": missing_cnt,
                    "invalid_pbr_material_indices": bad_pbr,
                    "invalid_texture_ref_material_indices": bad_tex,
                },
                "rationale": (
                    f"PBR material requirements failed (primitives missing material: {missing_cnt}, "
                    f"invalid pbrMetallicRoughness indices: {bad_pbr}, invalid texture reference indices: {bad_tex}); "
                    f"assign valid glTF 2.0 pbrMetallicRoughness materials to every mesh primitive."
                ),
            })

        if "webgpu_readiness.max_duplicate_materials" in failed:
            dup_count = materials["duplicate_material_count"]
            limit_dup = wg_policy["max_duplicate_materials"]
            dup_groups = [list(group) for group in materials["duplicate_material_groups"]]
            actions.append({
                "id": "dedupe-materials",
                "check": "webgpu_readiness.max_duplicate_materials",
                "severity": "error",
                "target": "materials",
                "operation": "dedupe_materials",
                "parameters": {
                    "measured_duplicate_materials": dup_count,
                    "target_max_duplicate_materials": limit_dup,
                    "duplicate_groups": dup_groups,
                    "recommended_command": "gltf-transform dedup <input.glb> <output.glb>",
                },
                "rationale": (
                    f"Detected {dup_count} canonical duplicate PBR material definition(s) across groups "
                    f"{dup_groups} (limit {limit_dup}), causing redundant WebGPU PSO state switches; "
                    f"merge duplicates via `gltf-transform dedup`."
                ),
            })

        node_checks = [
            cid for cid in (
                "webgpu_readiness.max_empty_nodes",
                "webgpu_readiness.max_empty_node_ratio",
                "webgpu_readiness.max_node_depth",
            )
            if cid in failed
        ]
        if node_checks:
            params = {
                "measured_empty_nodes": scene_graph["empty_node_count"],
                "measured_total_nodes": scene_graph["total_nodes"],
                "measured_empty_node_ratio": scene_graph["empty_node_ratio"],
                "measured_max_node_depth": scene_graph["max_node_depth"],
                "failed_checks": node_checks,
                "recommended_command": "gltf-transform flatten <input.glb> <output.glb>",
            }
            reasons = []
            if "max_empty_nodes" in wg_policy:
                params["target_max_empty_nodes"] = wg_policy["max_empty_nodes"]
                if "webgpu_readiness.max_empty_nodes" in failed:
                    reasons.append(
                        f"empty nodes ({scene_graph['empty_node_count']} > {wg_policy['max_empty_nodes']})"
                    )
            if "max_empty_node_ratio" in wg_policy:
                params["target_max_empty_node_ratio"] = wg_policy["max_empty_node_ratio"]
                if "webgpu_readiness.max_empty_node_ratio" in failed:
                    reasons.append(
                        f"empty node ratio ({scene_graph['empty_node_ratio']} > {wg_policy['max_empty_node_ratio']})"
                    )
            if "max_node_depth" in wg_policy:
                params["target_max_node_depth"] = wg_policy["max_node_depth"]
                if "webgpu_readiness.max_node_depth" in failed:
                    reasons.append(
                        f"scene depth ({scene_graph['max_node_depth']} > {wg_policy['max_node_depth']})"
                    )
            actions.append({
                "id": "flatten-empty-nodes",
                "check": node_checks[0],
                "severity": "error",
                "target": "scene_graph",
                "operation": "flatten_empty_nodes",
                "parameters": params,
                "rationale": (
                    f"Scene graph exceeds contract bounds ({'; '.join(reasons)}) across "
                    f"{scene_graph['total_nodes']} node(s); collapse transform-only wrappers via "
                    f"`gltf-transform flatten`."
                ),
            })

    return {
        "schema_version": "1.0",
        "needs_repair": bool(actions),
        "actions": actions,
    }
