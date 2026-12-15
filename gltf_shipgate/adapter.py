"""Compose fixed parsers; do not implement a second GLB/geometry decoder."""

import hashlib
import math
from pathlib import Path
import struct

from .errors import GateError
from .webgpu import (
    WEBGPU_ALLOWED_EXTENSIONS,
    compute_scene_bounds,
    inspect_webgpu_readiness,
    parse_glb_chunks,
)
from ._vendor.mesh_lint.parsers import MAX_GLB_BYTES, MeshParseError, parse_glb
from ._vendor.polybudget.errors import InputError, bounded_read_bytes, is_reparse_or_symlink, parse_strict_json
from ._vendor.polybudget.glb_parser import parse_asset


def safe_path(path):
    path = Path(path).absolute()
    if any(is_reparse_or_symlink(p) for p in (path, *path.parents)):
        raise GateError("E_UNSAFE_PATH")
    return path


def read_input(path, limit):
    try:
        return bounded_read_bytes(safe_path(path), limit, "input")
    except InputError as exc:
        raise GateError("E_UNSAFE_PATH" if exc.code == "E_UNSAFE_PATH" else "E_ASSET") from exc
    except (OSError, ValueError) as exc:
        if isinstance(exc, GateError):
            raise
        raise GateError("E_ASSET") from exc


def _validate_node_forest(raw):
    """Validate all node links before an upstream recursive resource traversal."""
    try:
        magic, version, length, size, kind = struct.unpack_from("<4sIII4s", raw)
        if (magic != b"glTF" or version != 2 or length != len(raw)
                or kind != b"JSON" or size % 4 or 20 + size > length):
            raise ValueError("Invalid bounded GLB JSON header")
        model = parse_strict_json(raw[20:20 + size])
        if not isinstance(model, dict):
            raise ValueError("Expected object")
        nodes = model.get("nodes", [])
        if not isinstance(nodes, list) or any(not isinstance(n, dict) for n in nodes):
            raise ValueError("Invalid nodes")
        parents = [0] * len(nodes)
        for node in nodes:
            children = node.get("children", [])
            if not isinstance(children, list):
                raise ValueError("Invalid children")
            for child in children:
                if type(child) is not int or not 0 <= child < len(nodes) or parents[child]:
                    raise ValueError("Invalid child index or multiple parents")
                parents[child] = 1
        roots = {index for index, count in enumerate(parents) if not count}
        pending = list(roots)
        visited = 0
        while pending:
            node = nodes[pending.pop()]
            visited += 1
            for child in node.get("children", []):
                parents[child] -= 1
                if not parents[child]:
                    pending.append(child)
        if visited != len(nodes):
            raise ValueError("Cycle in node hierarchy")
        scenes = model.get("scenes", [])
        if not isinstance(scenes, list) or any(not isinstance(scene, dict) for scene in scenes):
            raise ValueError("Invalid scenes")
        for scene in scenes:
            scene_roots = scene.get("nodes", [])
            if not isinstance(scene_roots, list):
                raise ValueError("Invalid scene roots")
            seen = set()
            for root in scene_roots:
                if type(root) is not int or root not in roots or root in seen:
                    raise ValueError("Invalid or repeated scene root")
                seen.add(root)
    except (InputError, ValueError, TypeError, struct.error, RecursionError) as exc:
        raise GateError("E_ASSET") from exc


def inspect_asset(path, *, webgpu_readiness=False):
    path = safe_path(path)
    if path.suffix.lower() != ".glb":
        raise GateError("E_UNSUPPORTED")
    raw = read_input(path, MAX_GLB_BYTES)
    digest = hashlib.sha256(raw).hexdigest()
    _validate_node_forest(raw)

    if not webgpu_readiness:
        try:
            mesh = parse_glb(path)
            resource = parse_asset(path)
        except MeshParseError as exc:
            text = str(exc).lower()
            unsupported = any(word in text for word in (
                "outside static", "unsupported", "single embedded", "external images", "readable png/jpeg",
            ))
            raise GateError("E_UNSUPPORTED" if unsupported else "E_ASSET") from exc
        except InputError as exc:
            raise GateError("E_UNSAFE_PATH" if exc.code == "E_UNSAFE_PATH" else "E_ASSET") from exc
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error,
                RecursionError, OverflowError) as exc:
            raise GateError("E_ASSET") from exc
        if (set(resource.extensions_used) | set(resource.extensions_required)) - {"KHR_materials_unlit"}:
            raise GateError("E_UNSUPPORTED")
        if (mesh.triangle_count != resource.triangle_count
                or mesh.primitive_count != resource.draw_call_estimate
                or resource.asset_sha256 != digest
                or hashlib.sha256(read_input(path, MAX_GLB_BYTES)).hexdigest() != digest):
            raise GateError("E_INCONSISTENT")

        low = [math.inf] * 3
        high = [-math.inf] * 3
        for triangle in mesh.triangles_mm:
            for point in triangle:
                for axis in range(3):
                    low[axis] = min(low[axis], point[axis] / 1000.0)
                    high[axis] = max(high[axis], point[axis] / 1000.0)
        dimensions = [high[i] - low[i] for i in range(3)]
        centre = [low[i] / 2 + high[i] / 2 for i in range(3)]
        if not all(math.isfinite(v) for v in (*low, *high, *dimensions, *centre)):
            raise GateError("E_ASSET")
        return digest, {
            "world_bounds_m": {"min": low, "max": high},
            "dimensions_m": dimensions,
            "ground_min_y_m": low[1],
            "origin_to_center_m": centre,
            "resources": {
                "triangles": mesh.triangle_count,
                "draw_calls_estimate": resource.draw_call_estimate,
                "max_texture_dimension": resource.max_texture_dimension,
                "texture_vram_bytes_estimate": resource.total_texture_vram_bytes,
                "file_bytes": len(raw),
                "materials_in_file": resource.material_count,
                "images_in_file": resource.image_count,
            },
        }

    # Opt-in WebGPU / TSL readiness path: preserves static safety guarantees while
    # allowing KTX2/WebP textures, Meshopt/Draco/quantization, and KHR_lights_punctual.
    try:
        resource = parse_asset(path)
    except InputError as exc:
        raise GateError("E_UNSAFE_PATH" if exc.code == "E_UNSAFE_PATH" else "E_ASSET") from exc
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error,
            RecursionError, OverflowError) as exc:
        raise GateError("E_ASSET") from exc

    all_exts = set(resource.extensions_used) | set(resource.extensions_required)
    if all_exts - WEBGPU_ALLOWED_EXTENSIONS:
        raise GateError("E_UNSUPPORTED")
    if resource.skin_count > 0 or resource.total_morph_targets > 0:
        raise GateError("E_UNSUPPORTED")

    model, bin_data = parse_glb_chunks(raw)
    if model.get("animations") or model.get("skins"):
        raise GateError("E_UNSUPPORTED")

    can_use_mesh_lint = (
        not (all_exts - {"KHR_materials_unlit"})
        and all(tex.detected_format in ("png", "jpeg") for tex in resource.textures)
    )
    if can_use_mesh_lint:
        try:
            mesh = parse_glb(path)
        except MeshParseError as exc:
            text = str(exc).lower()
            unsupported = any(word in text for word in (
                "outside static", "unsupported", "single embedded", "external images", "readable png/jpeg",
            ))
            raise GateError("E_UNSUPPORTED" if unsupported else "E_ASSET") from exc
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error,
                RecursionError, OverflowError) as exc:
            raise GateError("E_ASSET") from exc
        tri_count = mesh.triangle_count
        prim_count = mesh.primitive_count
        bounds_basis = "vertices"
        low = [math.inf] * 3
        high = [-math.inf] * 3
        for triangle in mesh.triangles_mm:
            for point in triangle:
                for axis in range(3):
                    low[axis] = min(low[axis], point[axis] / 1000.0)
                    high[axis] = max(high[axis], point[axis] / 1000.0)
    else:
        low, high, tri_count, prim_count, bounds_basis = compute_scene_bounds(model, bin_data)

    webgpu_data = inspect_webgpu_readiness(model, bin_data, bounds_basis=bounds_basis)
    if (tri_count != resource.triangle_count
            or prim_count != resource.draw_call_estimate
            or resource.asset_sha256 != digest
            or webgpu_data["textures"]["image_count"] != resource.image_count
            or webgpu_data["textures"]["max_texture_dimension_px"] != resource.max_texture_dimension
            or hashlib.sha256(read_input(path, MAX_GLB_BYTES)).hexdigest() != digest):
        raise GateError("E_INCONSISTENT")

    dimensions = [high[i] - low[i] for i in range(3)]
    centre = [low[i] / 2 + high[i] / 2 for i in range(3)]
    if not all(math.isfinite(v) for v in (*low, *high, *dimensions, *centre)):
        raise GateError("E_ASSET")

    return digest, {
        "world_bounds_m": {"min": low, "max": high},
        "dimensions_m": dimensions,
        "ground_min_y_m": low[1],
        "origin_to_center_m": centre,
        "resources": {
            "triangles": tri_count,
            "draw_calls_estimate": resource.draw_call_estimate,
            "max_texture_dimension": resource.max_texture_dimension,
            "texture_vram_bytes_estimate": resource.total_texture_vram_bytes,
            "file_bytes": len(raw),
            "materials_in_file": resource.material_count,
            "images_in_file": resource.image_count,
        },
        "webgpu_readiness": webgpu_data,
    }
