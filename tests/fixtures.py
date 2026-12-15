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


def jpeg(width=64, height=32):
    sof0 = struct.pack(">BHHB", 8, height, width, 3) + b"\x01\x11\x00\x02\x11\x00\x03\x11\x00"
    return b"\xff\xd8\xff\xc0" + struct.pack(">H", len(sof0) + 2) + sof0 + b"\xff\xd9"


def webp_vp8x(width=128, height=64):
    payload = b"\x00\x00\x00\x00" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return b"RIFF" + struct.pack("<I", 4 + 8 + len(payload)) + b"WEBP" + b"VP8X" + struct.pack("<I", len(payload)) + payload


def webp_vp8(width=64, height=32):
    payload = b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", width, height)
    return b"RIFF" + struct.pack("<I", 4 + 8 + len(payload)) + b"WEBP" + b"VP8 " + struct.pack("<I", len(payload)) + payload


def webp_vp8l(width=48, height=24):
    bits = (width - 1) | ((height - 1) << 14)
    payload = b"\x2f" + struct.pack("<I", bits)
    return b"RIFF" + struct.pack("<I", 4 + 8 + len(payload)) + b"WEBP" + b"VP8L" + struct.pack("<I", len(payload)) + payload


def ktx2(width=512, height=512, vk_format=0, supercompression=1):
    header = (
        b"\xabKTX 20\xbb\r\n\x1a\n"
        + struct.pack("<9I", vk_format, 1, width, height, 0, 0, 1, 1, supercompression)
        + b"\x00" * 32
    )
    return header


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


def webgpu_contract():
    return {
        "schema_version": 1,
        "dimensions_m": {"expected": [1, 2, 3], "tolerance": 0.001},
        "ground_min_y_m": {"min": -0.001, "max": 0.001},
        "origin_to_center_m": {"min": [-0.001, 0.999, -0.001],
                               "max": [0.001, 1.001, 0.001]},
        "budgets": {"max_triangles": 50000, "max_draw_calls": 8, "max_texture_dimension": 2048,
                    "max_texture_vram_bytes": 16777216, "max_file_bytes": 10485760},
        "webgpu_readiness": {
            "require_texture_compression": True,
            "max_texture_dimension_px": 2048,
            "require_geometry_compression": True,
            "require_pbr_materials": True,
            "max_duplicate_materials": 0,
            "max_empty_nodes": 4,
            "max_empty_node_ratio": 0.5,
            "max_node_depth": 4,
        },
    }


def write_bloated_ai_glb(path, *, empty_nodes=22, duplicate_materials=3, png_size=512):
    """Synthetic bloated AI-like GLB: uncompressed PNG, deep empty wrappers, duplicate PBR materials, no mesh compression."""
    doc, data = model()
    image = png(width=png_size, height=png_size)
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(image)})
    data += image
    doc["buffers"][0]["byteLength"] = len(data)
    doc["images"] = [{"bufferView": 2, "mimeType": "image/png", "name": "PRIVATE_ai_diffuse"}]
    doc["textures"] = [{"source": 0}]
    doc["materials"] = [
        {
            "name": f"PRIVATE_Mat_{i}",
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "metallicFactor": 0.0,
                "roughnessFactor": 0.85,
                "baseColorTexture": {"index": 0},
            },
        }
        for i in range(1 + duplicate_materials)
    ]
    doc["meshes"][0]["primitives"][0]["material"] = 0
    nodes = [{"name": f"PRIVATE_Empty_{i}", "children": [i + 1]} for i in range(empty_nodes)]
    nodes.append({"name": "PRIVATE_Mesh", "mesh": 0})
    doc["nodes"] = nodes
    doc["scenes"] = [{"nodes": [0]}]
    Path(path).write_bytes(encode(doc, data))


def write_optimized_webgpu_glb(path, *, ktx2_size=512, geometry_ext="EXT_meshopt_compression"):
    """Synthetic WebGPU-ready compliant GLB: KTX2 + KHR_texture_basisu, Meshopt/Draco declared, 1 PBR mat, flat scene."""
    doc, data = model()
    image = ktx2(width=ktx2_size, height=ktx2_size, vk_format=0, supercompression=1)
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(data), "byteLength": len(image)})
    data += image
    doc["buffers"][0]["byteLength"] = len(data)
    doc["extensionsUsed"] = sorted({"KHR_texture_basisu", geometry_ext})
    doc["images"] = [{"bufferView": 2, "mimeType": "image/ktx2", "name": "PRIVATE_ktx2_albedo"}]
    doc["textures"] = [{"extensions": {"KHR_texture_basisu": {"source": 0}}}]
    doc["materials"] = [
        {
            "name": "PRIVATE_PBR_Clean",
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "metallicFactor": 0.0,
                "roughnessFactor": 0.85,
                "baseColorTexture": {"index": 0},
            },
        }
    ]
    doc["meshes"][0]["primitives"][0]["material"] = 0
    doc["nodes"] = [{"name": "PRIVATE_RootMesh", "mesh": 0}]
    doc["scenes"] = [{"nodes": [0]}]
    Path(path).write_bytes(encode(doc, data))
