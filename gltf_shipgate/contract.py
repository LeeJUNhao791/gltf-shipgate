"""Closed, finite schema version 1 and direct measured-versus-expected checks."""

import hashlib
import math

from .adapter import read_input
from .errors import GateError
from ._vendor.polybudget.errors import InputError, parse_strict_json


BUDGETS = {
    "max_triangles": ("triangles", "measured"),
    "max_draw_calls": ("draw_calls_estimate", "estimate"),
    "max_texture_dimension": ("max_texture_dimension", "measured"),
    "max_texture_vram_bytes": ("texture_vram_bytes_estimate", "estimate"),
    "max_file_bytes": ("file_bytes", "measured"),
}

WEBGPU_READINESS_BOOL_KEYS = (
    "require_texture_compression",
    "require_geometry_compression",
    "require_pbr_materials",
)
WEBGPU_READINESS_INT_KEYS = (
    "max_texture_dimension_px",
    "max_duplicate_materials",
    "max_empty_nodes",
    "max_node_depth",
)
WEBGPU_READINESS_FLOAT_KEYS = (
    "max_empty_node_ratio",
)
WEBGPU_READINESS_KEYS = frozenset(
    WEBGPU_READINESS_BOOL_KEYS + WEBGPU_READINESS_INT_KEYS + WEBGPU_READINESS_FLOAT_KEYS
)


def _keys(value, keys, optional=()):
    if not isinstance(value, dict):
        raise GateError("E_CONTRACT")
    required = set(keys)
    allowed = required | set(optional)
    actual = set(value)
    if not required.issubset(actual) or not actual.issubset(allowed):
        raise GateError("E_CONTRACT")


def _validate_webgpu_readiness(value):
    if not isinstance(value, dict) or not set(value).issubset(WEBGPU_READINESS_KEYS):
        raise GateError("E_CONTRACT")
    for key, val in value.items():
        if key in WEBGPU_READINESS_BOOL_KEYS:
            if type(val) is not bool:
                raise GateError("E_CONTRACT")
        elif key in WEBGPU_READINESS_INT_KEYS:
            if type(val) is not int or not 0 <= val <= 2**53 - 1:
                raise GateError("E_CONTRACT")
        elif key in WEBGPU_READINESS_FLOAT_KEYS:
            if type(val) not in (int, float) or not math.isfinite(val) or not 0.0 <= float(val) <= 1.0:
                raise GateError("E_CONTRACT")


def _number(value, minimum=None):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or (minimum is not None and value < minimum)):
        raise GateError("E_CONTRACT")


def _vector(value):
    if not isinstance(value, list) or len(value) != 3:
        raise GateError("E_CONTRACT")
    for number in value:
        _number(number)


def load_contract(path):
    try:
        raw = read_input(path, 65536)
        value = parse_strict_json(raw)
        _keys(value, ("schema_version", "dimensions_m", "ground_min_y_m", "origin_to_center_m", "budgets"),
              optional=("webgpu_readiness",))
        if type(value["schema_version"]) is not int or value["schema_version"] != 1:
            raise GateError("E_CONTRACT")
        dims = value["dimensions_m"]
        _keys(dims, ("expected", "tolerance"))
        _vector(dims["expected"])
        if any(v <= 0 for v in dims["expected"]):
            raise GateError("E_CONTRACT")
        _number(dims["tolerance"], 0)
        ground = value["ground_min_y_m"]
        _keys(ground, ("min", "max"))
        _number(ground["min"])
        _number(ground["max"])
        if ground["min"] > ground["max"]:
            raise GateError("E_CONTRACT")
        origin = value["origin_to_center_m"]
        _keys(origin, ("min", "max"))
        _vector(origin["min"])
        _vector(origin["max"])
        if any(a > b for a, b in zip(origin["min"], origin["max"])):
            raise GateError("E_CONTRACT")
        _keys(value["budgets"], BUDGETS)
        for limit in value["budgets"].values():
            if type(limit) is not int or not 0 <= limit <= 2**53 - 1:
                raise GateError("E_CONTRACT")
        if "webgpu_readiness" in value:
            _validate_webgpu_readiness(value["webgpu_readiness"])
        return value, hashlib.sha256(raw).hexdigest()
    except (GateError, InputError, ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise GateError("E_CONTRACT") from exc


def evaluate(measured, contract):
    checks = []

    def add(name, actual, expected, passed, kind="measured"):
        checks.append({"id": name, "measured": actual, "expected": expected, "kind": kind,
                       "status": "pass" if passed else "fail"})

    dims = contract["dimensions_m"]
    for axis, actual, expected in zip("xyz", measured["dimensions_m"], dims["expected"]):
        add("dimensions_m." + axis, actual, {"value": expected, "tolerance": dims["tolerance"]},
            abs(actual - expected) <= dims["tolerance"])
    ground = contract["ground_min_y_m"]
    actual = measured["ground_min_y_m"]
    add("ground_min_y_m", actual, ground, ground["min"] <= actual <= ground["max"])
    origin = contract["origin_to_center_m"]
    for axis, actual, low, high in zip("xyz", measured["origin_to_center_m"], origin["min"], origin["max"]):
        add("origin_to_center_m." + axis, actual, {"min": low, "max": high}, low <= actual <= high)
    for name, (metric, kind) in BUDGETS.items():
        actual = measured["resources"][metric]
        limit = contract["budgets"][name]
        add(name, actual, {"max": limit}, actual <= limit, kind)

    wg_policy = contract.get("webgpu_readiness")
    if wg_policy:
        wg = measured["webgpu_readiness"]
        textures = wg["textures"]
        geometry = wg["geometry"]
        materials = wg["materials"]
        scene_graph = wg["scene_graph"]

        if "require_texture_compression" in wg_policy:
            required = wg_policy["require_texture_compression"]
            actual = textures["all_textures_compressed"]
            add("webgpu_readiness.require_texture_compression", actual, {"required": required},
                (not required) or actual)
        if "max_texture_dimension_px" in wg_policy:
            limit = wg_policy["max_texture_dimension_px"]
            actual = textures["max_texture_dimension_px"]
            add("webgpu_readiness.max_texture_dimension_px", actual, {"max": limit}, actual <= limit)
        if "require_geometry_compression" in wg_policy:
            required = wg_policy["require_geometry_compression"]
            actual = geometry["has_geometry_compression"]
            add("webgpu_readiness.require_geometry_compression", actual, {"required": required},
                (not required) or actual)
        if "require_pbr_materials" in wg_policy:
            required = wg_policy["require_pbr_materials"]
            actual = materials["pbr_materials_valid"]
            add("webgpu_readiness.require_pbr_materials", actual, {"required": required},
                (not required) or actual)
        if "max_duplicate_materials" in wg_policy:
            limit = wg_policy["max_duplicate_materials"]
            actual = materials["duplicate_material_count"]
            add("webgpu_readiness.max_duplicate_materials", actual, {"max": limit}, actual <= limit)
        if "max_empty_nodes" in wg_policy:
            limit = wg_policy["max_empty_nodes"]
            actual = scene_graph["empty_node_count"]
            add("webgpu_readiness.max_empty_nodes", actual, {"max": limit}, actual <= limit)
        if "max_empty_node_ratio" in wg_policy:
            limit = wg_policy["max_empty_node_ratio"]
            actual = scene_graph["empty_node_ratio"]
            add("webgpu_readiness.max_empty_node_ratio", actual, {"max": limit}, actual <= limit)
        if "max_node_depth" in wg_policy:
            limit = wg_policy["max_node_depth"]
            actual = scene_graph["max_node_depth"]
            add("webgpu_readiness.max_node_depth", actual, {"max": limit}, actual <= limit)

    return checks
