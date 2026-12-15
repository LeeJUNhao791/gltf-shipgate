"""Opt-in static WebGPU / TSL & AI-3D pipeline readiness inspection (stdlib only)."""

from __future__ import annotations

import base64
import json
import math
import struct
from typing import Any

from .errors import GateError
from ._vendor.mesh_lint.parsers import MAX_GLB_FACES, MAX_GLB_VERTICES
from ._vendor.polybudget.errors import InputError, parse_strict_json


WEBGPU_ALLOWED_EXTENSIONS = frozenset({
    "KHR_materials_unlit",
    "KHR_texture_basisu",
    "EXT_texture_webp",
    "EXT_meshopt_compression",
    "KHR_draco_mesh_compression",
    "KHR_mesh_quantization",
    "KHR_lights_punctual",
})

_IDENTITY_4X4 = (
    (1.0, 0.0, 0.0, 0.0),
    (0.0, 1.0, 0.0, 0.0),
    (0.0, 0.0, 1.0, 0.0),
    (0.0, 0.0, 0.0, 1.0),
)
_INDEX_FORMATS = {5121: "B", 5123: "H", 5125: "I"}
_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_KTX2_SIG = b"\xabKTX 20\xbb\r\n\x1a\n"
_JPEG_SOF_MARKERS = {
    0xC0, 0xC1, 0xC2, 0xC3,
    0xC5, 0xC6, 0xC7,
    0xC9, 0xCA, 0xCB,
    0xCD, 0xCE, 0xCF,
}
_TEXTURE_REF_FIELDS = (
    ("pbr", "baseColorTexture"),
    ("pbr", "metallicRoughnessTexture"),
    ("mat", "normalTexture"),
    ("mat", "occlusionTexture"),
    ("mat", "emissiveTexture"),
)


def parse_glb_chunks(raw: bytes) -> tuple[dict[str, Any], memoryview]:
    """Parse GLB 2.0 JSON root object and embedded BIN buffer view."""
    if len(raw) < 20:
        raise GateError("E_ASSET")
    magic, version, length = struct.unpack_from("<4sII", raw, 0)
    if (magic, version, length) != (b"glTF", 2, len(raw)):
        raise GateError("E_ASSET")

    chunks: dict[bytes, memoryview] = {}
    offset = 12
    while offset < length:
        if offset + 8 > length:
            raise GateError("E_ASSET")
        size, kind = struct.unpack_from("<I4s", raw, offset)
        start = offset + 8
        end = start + size
        if size % 4 or end > length or (offset == 12 and kind != b"JSON"):
            raise GateError("E_ASSET")
        if kind in (b"JSON", b"BIN\0"):
            if kind in chunks:
                raise GateError("E_ASSET")
            chunks[kind] = memoryview(raw)[start:end]
        offset = end

    if b"JSON" not in chunks:
        raise GateError("E_ASSET")
    try:
        model = parse_strict_json(bytes(chunks[b"JSON"]))
    except (InputError, ValueError, TypeError, RecursionError) as exc:
        raise GateError("E_ASSET") from exc
    if not isinstance(model, dict) or model.get("asset", {}).get("version") != "2.0":
        raise GateError("E_ASSET")
    if model["asset"].get("minVersion", "2.0") != "2.0":
        raise GateError("E_UNSUPPORTED")

    buffers = model.get("buffers", [])
    if not isinstance(buffers, list) or len(buffers) != 1 or not isinstance(buffers[0], dict):
        raise GateError("E_UNSUPPORTED")
    if "uri" in buffers[0] or b"BIN\0" not in chunks:
        raise GateError("E_UNSUPPORTED")
    bin_chunk = chunks[b"BIN\0"]
    byte_length = buffers[0].get("byteLength", -1)
    if type(byte_length) is not int or not 0 < byte_length <= len(bin_chunk) <= byte_length + 3:
        raise GateError("E_ASSET")
    return model, bin_chunk[:byte_length]


def probe_image_header(raw: bytes | memoryview, declared_mime: str = "") -> dict[str, Any]:
    """Probe PNG, JPEG, WebP (VP8/VP8L/VP8X), or KTX2 header bytes using stdlib only."""
    length = len(raw)
    head = bytes(raw[:16])

    # PNG IHDR
    if length >= 24 and head.startswith(_PNG_SIG) and bytes(raw[12:16]) == b"IHDR":
        width, height = struct.unpack_from(">II", raw, 16)
        if width > 0 and height > 0:
            return {
                "detected_format": "png",
                "mime_type": "image/png",
                "width": int(width),
                "height": int(height),
                "compressed_format": False,
            }

    # JPEG SOF
    if length >= 4 and head[:2] == b"\xff\xd8":
        offset = 2
        while offset + 1 < length:
            if raw[offset] != 0xFF:
                offset += 1
                continue
            while offset < length and raw[offset] == 0xFF:
                offset += 1
            if offset >= length:
                break
            marker = raw[offset]
            offset += 1
            if marker in (0x00, 0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
                continue
            if marker in (0xD9, 0xDA):
                break
            if offset + 2 > length:
                break
            seg_len = struct.unpack_from(">H", raw, offset)[0]
            if seg_len < 2 or offset + seg_len > length:
                break
            if marker in _JPEG_SOF_MARKERS and seg_len >= 7:
                height, width = struct.unpack_from(">HH", raw, offset + 3)
                if width > 0 and height > 0:
                    return {
                        "detected_format": "jpeg",
                        "mime_type": "image/jpeg",
                        "width": int(width),
                        "height": int(height),
                        "compressed_format": False,
                    }
                break
            offset += seg_len
        return {
            "detected_format": "jpeg",
            "mime_type": declared_mime or "image/jpeg",
            "width": None,
            "height": None,
            "compressed_format": False,
        }

    # WebP (RIFF....WEBP + VP8X / VP8  / VP8L)
    if length >= 25 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        chunk = bytes(raw[12:16])
        width = None
        height = None
        if chunk == b"VP8X" and length >= 30:
            width = int.from_bytes(raw[24:27], "little") + 1
            height = int.from_bytes(raw[27:30], "little") + 1
        elif chunk == b"VP8 " and length >= 30 and bytes(raw[23:26]) == b"\x9d\x01\x2a":
            w_raw, h_raw = struct.unpack_from("<HH", raw, 26)
            w_val = w_raw & 0x3FFF
            h_val = h_raw & 0x3FFF
            if w_val > 0 and h_val > 0:
                width, height = int(w_val), int(h_val)
        elif chunk == b"VP8L" and length >= 25 and raw[20] == 0x2F:
            bits = struct.unpack_from("<I", raw, 21)[0]
            width = int((bits & 0x3FFF) + 1)
            height = int(((bits >> 14) & 0x3FFF) + 1)
        return {
            "detected_format": "webp",
            "mime_type": "image/webp",
            "width": width,
            "height": height,
            "compressed_format": True,
        }

    # KTX2 (12-byte identifier + 68-byte header fields)
    if length >= 80 and head.startswith(_KTX2_SIG):
        _vk_fmt, _type_size, width, height = struct.unpack_from("<4I", raw, 12)
        if width > 0 and height > 0:
            return {
                "detected_format": "ktx2",
                "mime_type": "image/ktx2",
                "width": int(width),
                "height": int(height),
                "compressed_format": True,
            }
        return {
            "detected_format": "ktx2",
            "mime_type": "image/ktx2",
            "width": None,
            "height": None,
            "compressed_format": True,
        }

    return {
        "detected_format": "unknown",
        "mime_type": declared_mime or "application/octet-stream",
        "width": None,
        "height": None,
        "compressed_format": False,
    }


def _node_matrix(node: dict[str, Any]) -> tuple[tuple[float, float, float, float], ...]:
    for name, size in (("matrix", 16), ("translation", 3), ("scale", 3), ("rotation", 4)):
        if name in node:
            values = node[name]
            if (not isinstance(values, list) or len(values) != size
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in values)):
                raise GateError("E_ASSET")
    if "matrix" in node:
        m = node["matrix"]
        if any(name in node for name in ("translation", "rotation", "scale")):
            raise GateError("E_ASSET")
        if [m[i] for i in (3, 7, 11, 15)] != [0, 0, 0, 1]:
            raise GateError("E_ASSET")
        return tuple(tuple(float(m[4 * col + row]) for col in range(4)) for row in range(4))
    tx, ty, tz = (float(v) for v in node.get("translation", (0.0, 0.0, 0.0)))
    sx, sy, sz = (float(v) for v in node.get("scale", (1.0, 1.0, 1.0)))
    x, y, z, w = (float(v) for v in node.get("rotation", (0.0, 0.0, 0.0, 1.0)))
    if not math.isclose(math.hypot(x, y, z, w), 1.0, rel_tol=1e-5):
        raise GateError("E_ASSET")
    return (
        ((1.0 - 2.0 * (y * y + z * z)) * sx, 2.0 * (x * y - z * w) * sy, 2.0 * (x * z + y * w) * sz, tx),
        (2.0 * (x * y + z * w) * sx, (1.0 - 2.0 * (x * x + z * z)) * sy, 2.0 * (y * z - x * w) * sz, ty),
        (2.0 * (x * z - y * w) * sx, 2.0 * (y * z + x * w) * sy, (1.0 - 2.0 * (x * x + y * y)) * sz, tz),
        (0.0, 0.0, 0.0, 1.0),
    )


def _mat4_mul(
    a: tuple[tuple[float, ...], ...],
    b: tuple[tuple[float, ...], ...],
) -> tuple[tuple[float, ...], ...]:
    cols = tuple(zip(*b))
    return tuple(
        tuple(sum(x * y for x, y in zip(row, col)) for col in cols)
        for row in a
    )


def _transform_point(
    mat: tuple[tuple[float, ...], ...],
    point: tuple[float, float, float],
) -> tuple[float, float, float]:
    x, y, z = point
    out = []
    for row in mat[:3]:
        val = row[0] * x + row[1] * y + row[2] * z + row[3]
        if not math.isfinite(val):
            raise GateError("E_ASSET")
        out.append(0.0 if val == 0.0 else val)
    return (out[0], out[1], out[2])


def _read_uncompressed_positions(
    model: dict[str, Any],
    bin_data: memoryview,
    accessor: dict[str, Any],
) -> list[tuple[float, float, float]] | None:
    if (accessor.get("componentType") != 5126
            or accessor.get("type") != "VEC3"
            or accessor.get("normalized")
            or "sparse" in accessor
            or "bufferView" not in accessor):
        return None
    buffer_views = model.get("bufferViews", [])
    bv_idx = accessor["bufferView"]
    if type(bv_idx) is not int or not 0 <= bv_idx < len(buffer_views):
        raise GateError("E_ASSET")
    bv = buffer_views[bv_idx]
    if not isinstance(bv, dict):
        raise GateError("E_ASSET")
    bv_exts = bv.get("extensions")
    if isinstance(bv_exts, dict) and "EXT_meshopt_compression" in bv_exts:
        return None
    if bv.get("buffer") != 0:
        raise GateError("E_UNSUPPORTED")
    start = bv.get("byteOffset", 0)
    length = bv.get("byteLength")
    acc_offset = accessor.get("byteOffset", 0)
    count = accessor.get("count")
    stride = bv.get("byteStride", 12)
    if any(type(v) is not int for v in (start, length, acc_offset, count, stride)):
        raise GateError("E_ASSET")
    if count < 1 or stride < 12 or acc_offset < 0 or start < 0:
        raise GateError("E_ASSET")
    if start + length > len(bin_data) or acc_offset + (count - 1) * stride + 12 > length:
        raise GateError("E_ASSET")
    layout = struct.Struct("<3f")
    pts = [layout.unpack_from(bin_data, start + acc_offset + i * stride) for i in range(count)]
    for pt in pts:
        if not all(math.isfinite(v) for v in pt):
            raise GateError("E_ASSET")
    return pts


def _accessor_min_max_corners(accessor: dict[str, Any]) -> list[tuple[float, float, float]]:
    mn = accessor.get("min")
    mx = accessor.get("max")
    if (not isinstance(mn, list) or not isinstance(mx, list)
            or len(mn) != 3 or len(mx) != 3):
        raise GateError("E_UNSUPPORTED")
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (*mn, *mx)):
        raise GateError("E_ASSET")
    if any(a > b for a, b in zip(mn, mx)):
        raise GateError("E_ASSET")
    return [
        (float(x), float(y), float(z))
        for x in (mn[0], mx[0])
        for y in (mn[1], mx[1])
        for z in (mn[2], mx[2])
    ]


def compute_scene_bounds(
    model: dict[str, Any],
    bin_data: memoryview,
) -> tuple[list[float], list[float], int, int, str]:
    """Compute world-space bounds (metres) for a static WebGPU-enabled GLB."""
    if model.get("animations") or model.get("skins"):
        raise GateError("E_UNSUPPORTED")

    scenes = model.get("scenes", [])
    if not isinstance(scenes, list) or not scenes:
        raise GateError("E_ASSET")
    scene_idx = model.get("scene", 0)
    if type(scene_idx) is not int or not 0 <= scene_idx < len(scenes):
        raise GateError("E_ASSET")
    scene = scenes[scene_idx]
    nodes = model.get("nodes", [])
    meshes = model.get("meshes", [])
    accessors = model.get("accessors", [])
    if not isinstance(nodes, list) or not isinstance(meshes, list) or not isinstance(accessors, list):
        raise GateError("E_ASSET")

    low = [math.inf, math.inf, math.inf]
    high = [-math.inf, -math.inf, -math.inf]
    triangle_count = 0
    primitive_count = 0
    expanded_vertices = 0
    used_accessor_fallback = False

    pending: list[tuple[int, tuple[tuple[float, ...], ...]]] = [
        (node_id, _IDENTITY_4X4) for node_id in scene.get("nodes", [])
    ]
    visited: set[int] = set()

    while pending:
        node_id, parent_mat = pending.pop()
        if node_id in visited or type(node_id) is not int or not 0 <= node_id < len(nodes):
            raise GateError("E_ASSET")
        visited.add(node_id)
        node = nodes[node_id]
        if "skin" in node:
            raise GateError("E_UNSUPPORTED")
        world = _mat4_mul(parent_mat, _node_matrix(node))
        for child_id in node.get("children", []):
            pending.append((child_id, world))
        if "mesh" not in node:
            continue
        mesh_idx = node["mesh"]
        if type(mesh_idx) is not int or not 0 <= mesh_idx < len(meshes):
            raise GateError("E_ASSET")
        mesh = meshes[mesh_idx]
        if not isinstance(mesh, dict):
            raise GateError("E_ASSET")
        for prim in mesh.get("primitives", []):
            if not isinstance(prim, dict):
                raise GateError("E_ASSET")
            if prim.get("targets"):
                raise GateError("E_UNSUPPORTED")
            mode = prim.get("mode", 4)
            if mode not in (4, 5, 6):
                raise GateError("E_UNSUPPORTED")
            attrs = prim.get("attributes", {})
            if not isinstance(attrs, dict) or "POSITION" not in attrs:
                raise GateError("E_ASSET")
            pos_idx = attrs["POSITION"]
            if type(pos_idx) is not int or not 0 <= pos_idx < len(accessors):
                raise GateError("E_ASSET")
            pos_acc = accessors[pos_idx]
            pos_count = pos_acc.get("count")
            if type(pos_count) is not int or not 1 <= pos_count <= MAX_GLB_VERTICES - expanded_vertices:
                raise GateError("E_ASSET")
            expanded_vertices += pos_count

            if "indices" in prim:
                idx_acc_id = prim["indices"]
                if type(idx_acc_id) is not int or not 0 <= idx_acc_id < len(accessors):
                    raise GateError("E_ASSET")
                idx_acc = accessors[idx_acc_id]
                idx_count = idx_acc.get("count")
                if (type(idx_count) is not int or idx_count < 1
                        or idx_acc.get("type") != "SCALAR"
                        or idx_acc.get("componentType") not in _INDEX_FORMATS):
                    raise GateError("E_ASSET")
                elem_count = idx_count
            else:
                elem_count = pos_count

            face_count = elem_count // 3 if mode == 4 else max(0, elem_count - 2)
            if mode == 4 and (elem_count % 3 != 0 or elem_count == 0):
                raise GateError("E_ASSET")
            if mode in (5, 6) and elem_count < 3:
                raise GateError("E_ASSET")
            if triangle_count + face_count > MAX_GLB_FACES:
                raise GateError("E_ASSET")
            triangle_count += face_count
            primitive_count += 1

            prim_exts = prim.get("extensions", {})
            has_prim_draco = isinstance(prim_exts, dict) and "KHR_draco_mesh_compression" in prim_exts
            points = None if has_prim_draco else _read_uncompressed_positions(model, bin_data, pos_acc)
            if points is None:
                used_accessor_fallback = True
                points = _accessor_min_max_corners(pos_acc)

            for pt in points:
                tx, ty, tz = _transform_point(world, pt)
                low[0] = min(low[0], tx)
                low[1] = min(low[1], ty)
                low[2] = min(low[2], tz)
                high[0] = max(high[0], tx)
                high[1] = max(high[1], ty)
                high[2] = max(high[2], tz)

    if triangle_count == 0 or not all(math.isfinite(v) for v in (*low, *high)):
        raise GateError("E_ASSET")
    basis = "accessor_min_max" if used_accessor_fallback else "vertices"
    return low, high, triangle_count, primitive_count, basis


def _clean_num(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return 0.0
        rounded = round(float(value), 6)
        return 0.0 if abs(rounded) < 1e-12 else rounded
    if isinstance(value, list):
        return [_clean_num(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean_num(v) for k, v in sorted(value.items())}
    return value


def _normalize_texture_info(info: Any, *, extra_defaults: dict[str, Any] | None = None) -> Any:
    if not isinstance(info, dict):
        return _clean_num(info)
    out: dict[str, Any] = {
        "index": info.get("index"),
        "texCoord": info.get("texCoord", 0),
    }
    if extra_defaults:
        for key, default in extra_defaults.items():
            out[key] = _clean_num(info.get(key, default))
    if "extensions" in info and isinstance(info["extensions"], dict):
        out["extensions"] = _clean_num(info["extensions"])
    return out


def _canonical_material_signature(material: dict[str, Any]) -> str:
    """Canonical JSON signature for a glTF 2.0 material ignoring name/extras."""
    pbr = material.get("pbrMetallicRoughness")
    canon: dict[str, Any] = {
        "alphaMode": material.get("alphaMode", "OPAQUE"),
        "alphaCutoff": _clean_num(material.get("alphaCutoff", 0.5)),
        "doubleSided": bool(material.get("doubleSided", False)),
        "emissiveFactor": _clean_num(material.get("emissiveFactor", [0.0, 0.0, 0.0])),
    }
    if isinstance(pbr, dict):
        canon_pbr: dict[str, Any] = {
            "baseColorFactor": _clean_num(pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])),
            "metallicFactor": _clean_num(pbr.get("metallicFactor", 1.0)),
            "roughnessFactor": _clean_num(pbr.get("roughnessFactor", 1.0)),
        }
        if "baseColorTexture" in pbr:
            canon_pbr["baseColorTexture"] = _normalize_texture_info(pbr["baseColorTexture"])
        if "metallicRoughnessTexture" in pbr:
            canon_pbr["metallicRoughnessTexture"] = _normalize_texture_info(pbr["metallicRoughnessTexture"])
        if "extensions" in pbr and isinstance(pbr["extensions"], dict):
            canon_pbr["extensions"] = _clean_num(pbr["extensions"])
        canon["pbrMetallicRoughness"] = canon_pbr
    elif "pbrMetallicRoughness" in material:
        canon["pbrMetallicRoughness"] = _clean_num(pbr)

    if "normalTexture" in material:
        canon["normalTexture"] = _normalize_texture_info(
            material["normalTexture"], extra_defaults={"scale": 1.0},
        )
    if "occlusionTexture" in material:
        canon["occlusionTexture"] = _normalize_texture_info(
            material["occlusionTexture"], extra_defaults={"strength": 1.0},
        )
    if "emissiveTexture" in material:
        canon["emissiveTexture"] = _normalize_texture_info(material["emissiveTexture"])
    if "extensions" in material and isinstance(material["extensions"], dict):
        canon["extensions"] = _clean_num(material["extensions"])

    return json.dumps(canon, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _valid_unit_float(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0.0 <= float(value) <= 1.0


def _texture_image_sources(texture: dict[str, Any]) -> tuple[int | None, int | None, int | None]:
    """Return (base_source, ktx2_source, webp_source) indices from a glTF texture object."""
    base_src = texture.get("source") if type(texture.get("source")) is int else None
    exts = texture.get("extensions")
    ktx2_src = None
    webp_src = None
    if isinstance(exts, dict):
        basisu = exts.get("KHR_texture_basisu")
        if isinstance(basisu, dict) and type(basisu.get("source")) is int:
            ktx2_src = basisu["source"]
        webp = exts.get("EXT_texture_webp")
        if isinstance(webp, dict) and type(webp.get("source")) is int:
            webp_src = webp["source"]
    return base_src, ktx2_src, webp_src


def _is_empty_node(node: dict[str, Any]) -> bool:
    if "mesh" in node or "camera" in node or "skin" in node:
        return False
    exts = node.get("extensions")
    if isinstance(exts, dict):
        for ext_name in exts:
            if isinstance(ext_name, str) and "light" in ext_name.lower():
                return False
    return True


def _compute_max_node_depth(model: dict[str, Any]) -> int:
    """Maximum hierarchy depth from selected-scene root nodes (0=empty, 1=flat roots)."""
    scenes = model.get("scenes", [])
    nodes = model.get("nodes", [])
    if not isinstance(scenes, list) or not scenes or not isinstance(nodes, list):
        return 0
    scene_idx = model.get("scene", 0)
    if type(scene_idx) is not int or not 0 <= scene_idx < len(scenes):
        return 0
    roots = scenes[scene_idx].get("nodes", [])
    if not isinstance(roots, list) or not roots:
        return 0

    max_depth = 0
    stack: list[tuple[int, int]] = [(root_idx, 1) for root_idx in roots]
    while stack:
        node_idx, depth = stack.pop()
        if depth > max_depth:
            max_depth = depth
        node = nodes[node_idx]
        for child_idx in node.get("children", []):
            stack.append((child_idx, depth + 1))
    return max_depth


def inspect_webgpu_readiness(
    model: dict[str, Any],
    bin_data: memoryview,
    *,
    bounds_basis: str = "vertices",
) -> dict[str, Any]:
    """Perform static WebGPU / TSL readiness inspection on a validated GLB model."""
    extensions_used = sorted({
        e for e in model.get("extensionsUsed", []) if isinstance(e, str)
    })
    extensions_required = sorted({
        e for e in model.get("extensionsRequired", []) if isinstance(e, str)
    })
    ext_used_set = set(extensions_used) | set(extensions_required)

    buffer_views = model.get("bufferViews", [])
    images_meta = model.get("images", [])
    textures_meta = model.get("textures", [])
    materials_meta = model.get("materials", [])
    meshes_meta = model.get("meshes", [])
    nodes_meta = model.get("nodes", [])

    # 1. Probe embedded images
    probed_images: list[dict[str, Any]] = []
    for img_idx, img in enumerate(images_meta):
        if not isinstance(img, dict):
            raise GateError("E_ASSET")
        declared_mime = str(img.get("mimeType") or "")
        if "bufferView" in img:
            bv_idx = img["bufferView"]
            if type(bv_idx) is not int or not 0 <= bv_idx < len(buffer_views):
                raise GateError("E_ASSET")
            bv = buffer_views[bv_idx]
            start = bv.get("byteOffset", 0)
            length = bv["byteLength"]
            if not 0 <= start <= start + length <= len(bin_data):
                raise GateError("E_ASSET")
            slice_bytes = bin_data[start:start + length]
            probed = probe_image_header(slice_bytes, declared_mime)
            byte_len = int(length)
        elif isinstance(img.get("uri"), str) and img["uri"].startswith("data:"):
            header, sep, b64 = img["uri"].partition(",")
            if not sep or ";base64" not in header.lower():
                raise GateError("E_ASSET")
            try:
                raw_img = base64.b64decode(b64, validate=True)
            except ValueError as exc:
                raise GateError("E_ASSET") from exc
            mime_from_uri = header[5:].split(";", 1)[0]
            probed = probe_image_header(raw_img, declared_mime or mime_from_uri)
            byte_len = len(raw_img)
        else:
            raise GateError("E_UNSAFE_PATH")

        if probed["width"] is None or probed["height"] is None:
            raise GateError("E_ASSET")

        probed_images.append({
            "index": img_idx,
            "declared_mime": declared_mime or probed["mime_type"],
            "detected_format": probed["detected_format"],
            "width": probed["width"],
            "height": probed["height"],
            "byte_length": byte_len,
            "compressed": bool(probed["compressed_format"]),
            "covered_by_extension": False,
        })

    # Determine texture-extension coverage for fallback PNG/JPEG images
    # An uncompressed image is covered iff at least one texture references it AND
    # every texture referencing it as `source` provides a valid KTX2 or WebP extension source.
    referencing_textures: dict[int, list[bool]] = {i: [] for i in range(len(probed_images))}
    has_basisu_ext = "KHR_texture_basisu" in ext_used_set
    has_webp_ext = "EXT_texture_webp" in ext_used_set
    for tex in textures_meta:
        if not isinstance(tex, dict):
            continue
        base_src, ktx2_src, webp_src = _texture_image_sources(tex)
        has_valid_ktx2_alt = (
            has_basisu_ext
            and ktx2_src is not None
            and 0 <= ktx2_src < len(probed_images)
            and probed_images[ktx2_src]["detected_format"] == "ktx2"
        )
        has_valid_webp_alt = (
            has_webp_ext
            and webp_src is not None
            and 0 <= webp_src < len(probed_images)
            and probed_images[webp_src]["detected_format"] == "webp"
        )
        if base_src is not None and 0 <= base_src < len(probed_images):
            referencing_textures[base_src].append(has_valid_ktx2_alt or has_valid_webp_alt)

    uncompressed_indices: list[int] = []
    compressed_count = 0
    for img_info in probed_images:
        idx = img_info["index"]
        if img_info["compressed"]:
            compressed_count += 1
        else:
            refs = referencing_textures.get(idx, [])
            if refs and all(refs):
                img_info["covered_by_extension"] = True
                compressed_count += 1
            else:
                uncompressed_indices.append(idx)

    max_tex_dim = max(
        (max(img["width"], img["height"]) for img in probed_images),
        default=0,
    )
    has_ktx2 = any(img["detected_format"] == "ktx2" for img in probed_images)
    has_webp = any(img["detected_format"] == "webp" for img in probed_images)

    # 2. Geometry compression declarations
    has_draco = "KHR_draco_mesh_compression" in ext_used_set
    has_meshopt = "EXT_meshopt_compression" in ext_used_set
    geom_exts = []
    if has_meshopt:
        geom_exts.append("EXT_meshopt_compression")
    if has_draco:
        geom_exts.append("KHR_draco_mesh_compression")

    # 3. Materials: PBR validity + texture index validation + canonical duplicate detection
    primitives_missing_material = 0
    for mesh in meshes_meta:
        if not isinstance(mesh, dict):
            continue
        for prim in mesh.get("primitives", []):
            if not isinstance(prim, dict):
                continue
            mat_idx = prim.get("material")
            if type(mat_idx) is not int or not 0 <= mat_idx < len(materials_meta):
                primitives_missing_material += 1

    invalid_pbr_indices: list[int] = []
    invalid_tex_ref_indices: list[int] = []
    sig_groups: dict[str, list[int]] = {}

    for mat_idx, mat in enumerate(materials_meta):
        if not isinstance(mat, dict):
            invalid_pbr_indices.append(mat_idx)
            continue

        pbr = mat.get("pbrMetallicRoughness")
        pbr_ok = isinstance(pbr, dict)
        if pbr_ok:
            if "baseColorFactor" in pbr:
                bcf = pbr["baseColorFactor"]
                if not isinstance(bcf, list) or len(bcf) != 4 or not all(_valid_unit_float(v) for v in bcf):
                    pbr_ok = False
            if "metallicFactor" in pbr and not _valid_unit_float(pbr["metallicFactor"]):
                pbr_ok = False
            if "roughnessFactor" in pbr and not _valid_unit_float(pbr["roughnessFactor"]):
                pbr_ok = False
        if not pbr_ok:
            invalid_pbr_indices.append(mat_idx)

        tex_ref_ok = True
        for scope, field in _TEXTURE_REF_FIELDS:
            container = pbr if scope == "pbr" else mat
            if not isinstance(container, dict) or field not in container:
                continue
            tinfo = container[field]
            if not isinstance(tinfo, dict):
                tex_ref_ok = False
                continue
            tex_idx = tinfo.get("index")
            if type(tex_idx) is not int or not 0 <= tex_idx < len(textures_meta):
                tex_ref_ok = False
                continue
            tex_obj = textures_meta[tex_idx]
            if not isinstance(tex_obj, dict):
                tex_ref_ok = False
                continue
            base_src, ktx2_src, webp_src = _texture_image_sources(tex_obj)
            candidate_sources = [s for s in (base_src, ktx2_src, webp_src) if s is not None]
            if not candidate_sources or any(not 0 <= s < len(probed_images) for s in candidate_sources):
                tex_ref_ok = False
        if not tex_ref_ok:
            invalid_tex_ref_indices.append(mat_idx)

        sig = _canonical_material_signature(mat)
        sig_groups.setdefault(sig, []).append(mat_idx)

    duplicate_groups = sorted(
        (group for group in sig_groups.values() if len(group) > 1),
        key=lambda g: g[0],
    )
    duplicate_material_count = sum(len(group) - 1 for group in duplicate_groups)
    pbr_materials_valid = (
        primitives_missing_material == 0
        and not invalid_pbr_indices
        and not invalid_tex_ref_indices
    )

    # 4. Scene graph empty nodes & depth
    total_nodes = len(nodes_meta)
    empty_node_count = sum(1 for node in nodes_meta if isinstance(node, dict) and _is_empty_node(node))
    empty_node_ratio = round(empty_node_count / total_nodes, 6) if total_nodes > 0 else 0.0
    max_node_depth = _compute_max_node_depth(model)

    return {
        "bounds_basis": bounds_basis,
        "extensions_used": extensions_used,
        "extensions_required": extensions_required,
        "textures": {
            "image_count": len(probed_images),
            "compressed_image_count": compressed_count,
            "uncompressed_image_count": len(uncompressed_indices),
            "uncompressed_image_indices": uncompressed_indices,
            "all_textures_compressed": len(uncompressed_indices) == 0,
            "has_ktx2": has_ktx2,
            "has_webp": has_webp,
            "max_texture_dimension_px": max_tex_dim,
            "images": probed_images,
        },
        "geometry": {
            "has_draco": has_draco,
            "has_meshopt": has_meshopt,
            "has_geometry_compression": has_draco or has_meshopt,
            "compression_extensions": geom_exts,
        },
        "materials": {
            "material_count": len(materials_meta),
            "primitives_missing_material_count": primitives_missing_material,
            "invalid_pbr_material_indices": invalid_pbr_indices,
            "invalid_texture_ref_material_indices": invalid_tex_ref_indices,
            "pbr_materials_valid": pbr_materials_valid,
            "duplicate_material_count": duplicate_material_count,
            "duplicate_material_groups": duplicate_groups,
        },
        "scene_graph": {
            "total_nodes": total_nodes,
            "empty_node_count": empty_node_count,
            "empty_node_ratio": empty_node_ratio,
            "max_node_depth": max_node_depth,
        },
    }
