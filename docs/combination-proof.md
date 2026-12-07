# Existing-tool combination proof

The first work step executed the existing CLIs, before this project's runtime
implementation, against the same unchanged real CAD GLB. The read-only local
proof retains full stdout/stderr, exact argv/cwd, exits, durations, source HEADs,
source/license hashes and the input hash in the validation handoff. No upstream
repository was modified.

## Reproduce the original combination

From a MeshLint checkout at `d760d3baca96a003faa03df6dee1aba75ec801f2`:

```sh
python -B -m mesh_lint check examples/ribbed-bracket/ribbed_bracket.glb --expect examples/ribbed-bracket/expected-glb.json --format agent-json
```

From a PolyBudget checkout at `1d226152f1e91140dc6d96e32b5d5f2f0aa0778b`, pass
the same retained GLB path:

```sh
python -B -m polybudget check /path/to/ribbed_bracket.glb
```

| Original tool | Exit | Actual result |
| --- | --- | --- |
| MeshLint | 1 | Dimensions, topology screen and resource budget passed; only `PIVOT_OFF_CENTER_XZ` failed under the default centred-origin policy |
| PolyBudget | 0 | Mobile-web resource budget passed: 1,044 triangles, 12 estimated draw calls, no images/texture memory, 36,708-byte GLB |

Measured world bounds in metres:
`[0,0,-0.028999999165534973]` to
`[0.05700000002980232,0.03500000014901161,0]`.
The scene origin is at a CAD corner. Minimum Y is 0; X/Z centre is approximately
`[0.0285,-0.0145]` m. No repair or origin rebase was performed.

## Why one explicit gate adds value

The two existing commands answer different policy questions. Their unchanged
parser results can be combined without building another geometry engine.
`gltf-shipgate` adds one closed contract, a common unit/frame, per-check
measured-versus-expected results, one deterministic privacy-preserving report
and coherent 0/1/2 exits. The real CAD contract explicitly permits its known
corner-origin placement. Its unified pass does not mean the default MeshLint
gate passed or that the asset was repaired.

## Fixed implementation reuse

- MeshLint `mesh_lint/parsers.py`: actual decoded float POSITIONs, supported
  indices/sparse accessors, affine/TRS/world transforms, expanded scene
  instances and static-profile rejection. Internally millimetres are converted
  back to glTF metres by the adapter.
- PolyBudget `polybudget/glb_parser.py`, `errors.py`, `texture_probe.py`:
  resource counts, strict duplicate-key parsing, bounded reads, unsafe URI/path
  rejection and image-header memory estimates. The adapter retains the narrower
  embedded PNG/JPEG/static intersection and checks parser counts agree.
- The fixed modules retain unused STL/glTF helpers to keep source copies
  byte-identical. Those input formats are not exposed by this package.
- No default Lighthouse score or compression recommendation is copied into the
  readiness policy. Missing normal/roughness textures are not universal errors.

Exact copied file hashes and immutable revisions are in
[`source-manifest.json`](source-manifest.json); complete MIT copyright and
permission notices ship in the source distribution and wheel.

## Related tools inspected but not bundled

`glb-dimension-check` at `7233908371b57cd34668faf7b699c53afcb89146` supplies
public example provenance and CAD design/frame evidence. Its independent
dimension parser would duplicate MeshLint's already-required geometry path, so
it is not bundled. `meshassert` at
`d6cd991541f188714d17892495a69ec2787b4198` compares STL/GLB CAD contracts and
offers STL topology checks; neither is required for this GLB-only gate.
They are not claimed as execution dependencies.

The CAD design source is 57 × 29 × 35 mm in CAD Z-up. Its export explicitly
converts to glTF Y-up metres, yielding X/Y/Z = 0.057/0.035/0.029 m. No engine
import, GPU work, timing guarantee or user adoption was checked by this proof.

## Node-forest safety follow-up

Source review found PolyBudget's recursive all-node validation revisits shared
child subgraphs. A retained test reproducer with just 35 inactive nodes exceeded
the five-second subprocess test bound; smaller inactive diamonds and repeated
children were wrongly accepted. Merely limiting input bytes did not mitigate
this repeated work.

The adapter now validates the bounded first GLB JSON chunk with the existing
strict JSON helper before calling either parser. An iterative parent count and
topological traversal reject invalid child indices, repeated children, multiple
parents and cycles in linear node/link work, including inactive nodes. This is
structural validation; it does not implement another geometry decoder.

The [glTF 2.0 hierarchy requirement](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#nodes-and-hierarchy)
requires disjoint strict trees. Reusing a root in different scenes is still
permitted and has its own passing regression. Invalid node hierarchies now yield
exit 2 with withheld measurements. The original vendor files and their hashes
remain byte-for-byte unchanged. RED/GREEN logs retain the original failures and
the successful identical regression commands. The test deadline is a regression
bound, not a universal asset-processing SLA.
