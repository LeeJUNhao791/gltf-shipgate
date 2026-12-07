"""Synthetic fixtures, authored for tests; not a real CAD or AI-generation claim."""

import json
from pathlib import Path
import struct
import zlib


def png(width=4, height=8, bit_depth=8):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    pixel = struct.pack(">4H", *(v * 257 for v in (80, 120, 160, 255))) if bit_depth == 16 else bytes([80, 120, 160, 255])
    pixels = b"".join(b"\0" + pixel * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bit_depth, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def model():
    points = [(-.5, 0, -1.5), (.5, 0, -1.5), (.5, 2, -1.5), (-.5, 2, -1.5),
              (-.5, 0, 1.5), (.5, 0, 1.5), (.5, 2, 1.5), (-.5, 2, 1.5)]
    indices = [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4,
               3, 7, 6, 3, 6, 2, 0, 4, 7, 0, 7, 3, 1, 2, 6, 1, 6, 5]
    data = struct.pack("<24f", *(v for p in points for v in p)) + struct.pack("<36H", *indices)
    doc = {
        "asset": {"version": "2.0", "generator": "gltf-shipgate synthetic test fixture"},
        "buffers": [{"byteLength": len(data)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 96},
                        {"buffer": 0, "byteOffset": 96, "byteLength": 72}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                       "min": [-.5, 0, -1.5], "max": [.5, 2, 1.5]},
                      {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0,
    }
    return doc, data


def encode(doc, data):
    text = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    text += b" " * (-len(text) % 4)
    payload = data + b"\0" * (-len(data) % 4)
    return (struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(payload))
            + struct.pack("<I4s", len(text), b"JSON") + text
            + struct.pack("<I4s", len(payload), b"BIN\0") + payload)


def write_glb(path, change=None, textured=False):
    doc, data = model()
    if textured:
        image = png()
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(image)})
        data += image
        doc["buffers"][0]["byteLength"] = len(data)
        doc["images"] = [{"bufferView": 2, "mimeType": "image/png", "name": "private image name"}]
        doc["textures"] = [{"source": 0}]
        doc["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
        doc["meshes"][0]["primitives"][0]["material"] = 0
    if change:
        change(doc)
    Path(path).write_bytes(encode(doc, data))


def contract():
    return {
        "schema_version": 1,
        "dimensions_m": {"expected": [1, 2, 3], "tolerance": 0.000001},
        "ground_min_y_m": {"min": -0.000001, "max": 0.000001},
        "origin_to_center_m": {"min": [-0.000001, 0.999999, -0.000001],
                               "max": [0.000001, 1.000001, 0.000001]},
        "budgets": {"max_triangles": 12, "max_draw_calls": 1, "max_texture_dimension": 8,
                    "max_texture_vram_bytes": 171, "max_file_bytes": 100000},
    }
