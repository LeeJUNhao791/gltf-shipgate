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


def _keys(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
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
        _keys(value, ("schema_version", "dimensions_m", "ground_min_y_m", "origin_to_center_m", "budgets"))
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
    return checks
