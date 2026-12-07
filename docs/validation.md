# Local validation record

This document retains the local alpha validation record from 2026-12-07.
Full commands and logs remain in the separate validation handoff; machine paths
and generated environments are excluded from Git. Subsequent [hosted CI](https://github.com/LeeJUNhao791/gltf-shipgate/actions/runs/47843322701)
passed all three Ubuntu Python 3.11/3.12/3.13 jobs, each running the 22-test suite,
distribution builds and an isolated installed-wheel check of the real CAD example.

## Tests and TDD

| Check actually run | Result |
| --- | --- |
| Core TDD RED before implementation | Four test methods, ten missing-CLI assertion failures, exit 1 |
| Identical core TDD GREEN | Four methods passed, exit 0 |
| Boundary RED: unknown extension / empty output argument | Two assertions failed on previous behavior, exit 1 |
| Identical boundary GREEN | Both methods passed, exit 0 |
| Node-forest RED | Unused diamond/repeated-child inputs wrongly passed; unused 35-node DAG hit the 5-second test bound; three failures |
| Identical node-forest GREEN | Three methods passed, including shared root across different scenes, exit 0 |
| PNG bit-depth RED | Existing numeric estimates passed; report's universal RGBA8 explanation failed, exit 1 |
| Identical PNG bit-depth GREEN | One method passed across 8/16-bit PNG and one/two images, exit 0 |
| Full suite, Python 3.12.7 | 22 methods passed, exit 0 |
| Full suite, Python 3.13.15 | 22 methods passed, exit 0 |

The suite covers dimensions and 1000× mismatches, ground/origin policy, each
resource ceiling, real PNG header estimates, malformed GLBs/contracts,
unknown/compressed extensions, animation/skin rejection, nested rotation/TRS,
column-major matrices, shared meshes, network refusal, privacy/determinism,
create-only outputs and input immutability. Methods contain multiple subcases.
Node-forest regression cases cover inactive diamonds, repeated children, invalid
indices and cycles. A five-second subprocess deadline on the small DAG control
prevents a hanging regression test; it is not a processing-time promise.
PNG cases use complete synthetic 4×8 RGBA PNGs with valid compressed scanlines:
8-bit/16-bit estimates are 171/341 bytes for one image and 342/682 for two.
This verifies per-image rounding before summation. Contract limits, process
exits and formatted report explanations agree; the original numeric/vendor
behavior remains unchanged. Fresh installed-wheel checks retain the same
contrast and the independent reviewer's 16-bit repro, with input hashes.

## Build and isolated wheel

Wheel/sdist builds used Python 3.12, `build==1.3.0`, `setuptools==80.9.0`,
`wheel==0.45.1`, `packaging==25.0`, `pyproject_hooks==1.2.0` and
`colorama==0.4.6` in a dedicated environment. Wheel contents were checked for
exact vendor hashes, original licences, packaged source manifest and full
third-party notices. The core has no dependency requirements.

Fresh wheel installations on 3.12 and 3.13 ran with `-I -B` from outside the
checkout, using copied example inputs. Every loaded package module identity
was asserted to reside in that environment's `site-packages`.

| Case on both installed versions | Exit / JSON status |
| --- | --- |
| Unchanged real CAD GLB, correct explicit contract | 0 / pass |
| Same real GLB, expected dimensions divided by 1000 | 1 / fail |
| Synthetic box, correct contract | 0 / pass |
| Synthetic box, 1000× mismatch | 1 / fail |
| Synthetic floating box | 1 / fail |
| Synthetic over-budget contract | 1 / fail |
| Synthetic unsupported extension declaration | 2 / unable |
| Malformed GLB | 2 / unable |
| Existing output directory | 2 / unable; original outputs unchanged |

Each process exit matched JSON `exit_code`/`status`; stdout equalled saved JSON.
Unable results contained no measurements or passing checks. Repeated checks
produced byte-identical JSON. Source and copied input hashes matched before/after.
The unchanged CAD SHA-256 is
`f03e4ea258ee833b745003156564cd8f1314cef8c6813b56cb6271c1506580cb`.

The 640×270 SVG was parsed as XML and visually rendered with an existing browser;
labels and values were readable. This was static SVG rendering, not a 3D engine
or GLB viewer import.

## Reproduce and evidence index

```sh
python -B -m unittest discover -s tests -v
python -B scripts/validate.py --python312 /path/to/python3.12 --python313 /path/to/python3.13 --evidence /path/to/new-evidence-directory
```

The evidence directory must be new. Build dependencies are retrieved only for
its dedicated environment. Asset CLI processes use no network. Evidence includes:

- `commands.json`: exact argv/cwd, expected/actual exits and measured durations.
- `*.stdout.txt`, `*.stderr.txt`: full output and actual test counts.
- `distribution-hashes.json`, `wheel-contents.json`: artifact hashes and contents.
- `installed-identity-312.stdout.txt`, `installed-identity-313.stdout.txt`: actual installed module locations.
- `inputs-before.json`, `inputs-after.json`, `outside-inputs-before.json`, `outside-inputs-after.json`: immutability records.
- `summary.json`: machine-checked outcomes and explicit engine/hosted-CI limits.
- `png-bit-depth-installed-checks.json`: 8/16-bit and per-image rounding checks, corrected JSON/Markdown basis and input hashes.
- Create-only per-case JSON/Markdown/SVG bundles under `outside-checkout/`.

The initial handoff also retains `combination-proof.json`, original MeshLint/
PolyBudget JSON and TDD RED/GREEN logs. They contain actual local paths and are
kept outside this repository. Portable revisions, commands and measurements are
in [combination-proof.md](combination-proof.md).

## Remaining limits

Python 3.11 was exercised in hosted Ubuntu CI, not in the earlier local Windows
validation. Hosted Windows CI, real engine import, GPU execution, CAD regeneration
and hardware were not run. No trusted Godot was found on PATH.
Unsupported-profile checks do not establish decoder correctness or universal
glTF validation. Build logs may state byte-compilation was disabled because
validation deliberately used `-B`.
