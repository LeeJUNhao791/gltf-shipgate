# Three actual CLI outcomes in a 15-second edited transcript

![Edited transcript of three actual CLI checks](assets/terminal-demo.gif)

This is a **15-second edited transcript rendering**, not a real-time screen recording. Each result is held for five seconds for readability; JSON fields are selected from actual captured stdout. The three checks took **0.786 seconds combined**, excluding fixture creation and bookkeeping. The displayed commands and exits were actually executed on Windows Python 3.11.4. Timings describe one local run, not a benchmark.

Runtime source: `162b5d3c9c1fc63b8b30e2a03be24b5b1172657e`. Documentation and media were added afterward; no runtime source changed during recording.

## Inputs and commands

Fresh synthetic GLB inputs were encoded with the repository's `tests/fixtures.py` helpers. `box.glb` is a 1 × 2 × 3 metre, 12-triangle box. The fail contract sets `max_triangles` to 0. `unsupported.glb` declares animation, outside the supported static profile. No existing asset was modified.

Set `PYTHONPATH` to the source checkout, then run from the directory containing the new fixture copies. These commands used the retained Python 3.11.4 environment. The fixture generation and exact policies are retained with the original records.

```sh
python -B -m gltf_shipgate check box.glb --contract box.contract.json
python -B -m gltf_shipgate check box.glb --contract over-budget.contract.json
python -B -m gltf_shipgate check unsupported.glb --contract box.contract.json
```

| JSON status | Actual exit | Actual elapsed |
| --- | --- | --- |
| `pass` | `0` | 0.323 s |
| `fail` | `1` | 0.283 s |
| `unable` | `2` | 0.180 s |

The pass satisfies the explicit synthetic contract. The fail identifies `max_triangles` with measured 12 and maximum 0. The unable result is `E_UNSUPPORTED`, with no measurements or checks. These are static CLI outcomes, not engine import, rendering, GPU, collision, LOD or manufacturing acceptance.

## Recreate the exact synthetic inputs

With the source checkout on `PYTHONPATH`, save this as `make_demo_inputs.py` in a
new working directory and run `python -B make_demo_inputs.py`. Then run the three
checks above. These create-only writes refuse existing input paths.

```python
import json
from pathlib import Path
from tests.fixtures import contract, encode, model

doc, data = model()
with Path("box.glb").open("xb") as output:
    output.write(encode(doc, data))
policy = contract()
with Path("box.contract.json").open("x", encoding="utf-8") as output:
    output.write(json.dumps(policy, indent=2))
policy["budgets"]["max_triangles"] = 0
with Path("over-budget.contract.json").open("x", encoding="utf-8") as output:
    output.write(json.dumps(policy, indent=2))
doc["animations"] = [{"channels": [], "samplers": []}]
with Path("unsupported.glb").open("xb") as output:
    output.write(encode(doc, data))
```

## Evidence and reproduction

[Edited evidence summary](demo-evidence.json) records the exact relative commands, statuses, stdout/stderr hashes, timings, source commit and input hashes. The maintainer retains the generator/recording/rendering scripts, full stdout/stderr, original command records and unchanged fixtures in `portfolio-execution-20261208/maintenance/gltf-shipgate` under the validation archive. The full records include local interpreter/source paths and are not bundled here. The GIF and public summary are edited presentation artifacts, not authenticated provenance.

The source-run environment used `PYTHONPATH`; it is separate from installed-wheel acceptance. Recreate fixtures in a new directory, select the same source commit and use the commands above. Actual timings may differ. The source fixtures were unchanged by inspection.

| Synthetic input | SHA-256 before and after |
| --- | --- |
| `box.contract.json` | `50f02c4517c4cb77ab461e4401017a57cb2bac24a112e6261f68239a30152fc0` |
| `box.glb` | `f52347736f808062aed30533225ebee0e7b3ab3c226b511c36f72752f1b8d41a` |
| `over-budget.contract.json` | `8232b6d584a6460f85aaa40626a00379653e2d1bee28a286bd0737187b16e4f2` |
| `unsupported.glb` | `cc89a7ac93d6e78c1d01a7bf169d70277eb25457412a5c7215520280d2296d43` |
