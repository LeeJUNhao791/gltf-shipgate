"""Create-only synthetic examples; no CAD, AI-generation or engine-import claim."""

import copy
import json
from pathlib import Path
import sys

from tests.fixtures import contract, encode, model


def generate(destination):
    destination = Path(destination)
    policy = contract()
    doc, data = model()
    floating = copy.deepcopy(doc)
    floating["nodes"][0]["translation"] = [0, .2, 0]
    compressed = copy.deepcopy(doc)
    compressed["extensionsUsed"] = ["KHR_draco_mesh_compression"]
    # Deliberately unsupported declaration; no fabricated Draco decoder payload.
    wrong = copy.deepcopy(policy)
    wrong["dimensions_m"]["expected"] = [.001, .002, .003]
    over = copy.deepcopy(policy)
    over["budgets"]["max_triangles"] = 1
    artifacts = {
        "synthetic-box.glb": encode(doc, data),
        "synthetic-floating.glb": encode(floating, data),
        "synthetic-unsupported.glb": encode(compressed, data),
        "box.contract.json": (json.dumps(policy, indent=2) + "\n").encode(),
        "1000x-mismatch.contract.json": (json.dumps(wrong, indent=2) + "\n").encode(),
        "over-budget.contract.json": (json.dumps(over, indent=2) + "\n").encode(),
    }
    if any((destination / name).exists() for name in artifacts):
        raise FileExistsError("Examples already exist; use a new directory.")
    destination.mkdir(exist_ok=True)
    for name, raw in artifacts.items():
        with (destination / name).open("xb") as stream:
            stream.write(raw)


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) == 2 else Path(__file__).parent)
