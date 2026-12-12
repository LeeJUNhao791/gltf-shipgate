# Runtime preview gate with released glstage

[简体中文](glstage-ci.zh-CN.md)

The [GLB runtime preview workflow](../.github/workflows/glstage.yml) runs on
pull requests and pushes to `main`. It uses released **glstage 0.1.0-preview.1**, separately
from the existing Python static checks. Python users need no Node dependency.
This is integration in our own maintained project, not third-party adoption.

## What blocks a change

| Independent check | Input | Passing condition |
| --- | --- | --- |
| `glstage / asset-gate` | Unmodified `examples/ribbed-bracket.glb` | CLI exit 0, native `pass`, seven retained PNGs and matching input/report hashes |
| `glstage / expected-controls` | Copies of the same bracket: unchanged, damaged magic, unknown required extension | Exact 0/`pass`, 1/`fail`/`content`, 2/`unable`/`unsupported` outcomes and retained reports |

The asset gate propagates content failure (1) and inability (2) as failed CI
steps. There is no `continue-on-error` or accepted `unable` result. The control
check succeeds only when its intentionally negative inputs return their expected
nonzero results; its green result does not mean damaged assets passed the gate.
Neither check makes itself a required branch-protection check; repository
maintainers select required checks in GitHub settings.

The bracket is an existing real OpenCascade CAD export: SHA-256
`f03e4ea258ee833b745003156564cd8f1314cef8c6813b56cb6271c1506580cb`.
[Provenance](../examples/provenance.json) records the source repositories,
revisions and coordinate conversion; [CAD-LICENSE](../examples/CAD-LICENSE)
retains its MIT notice. The existing `synthetic-*.glb` files remain synthetic
static-check examples. Runtime controls are generated only under `reports/`
and never replace or rewrite the bracket. Their unknown extension declaration
is an unsupported-input control, not a real compressed model or decoder test.

## Reproduce from the repository root

Use Node **22.14.0** and npm **10.9.2**. The private
[CI package](../.github/glstage/package.json) downloads the exact release TGZ.
Its lockfile binds the TGZ with SHA-256 SRI and fixes Playwright **1.65.2**,
playwright-core **1.65.2** and Three.js **0.187.0**, with registry integrity
hashes. Release TGZ SHA-256:
`a491fc1b65cb24b5cec155065d1a0640ff70abc6cb0b9b503cb09a5df78de6da`.
No package lifecycle scripts execute during installation.

Linux/macOS shell (Linux browser setup installs OS dependencies):

```sh
npm ci --prefix .github/glstage --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.github/glstage/.browsers"
node .github/glstage/node_modules/playwright/cli.js install --with-deps chromium --only-shell
node .github/glstage/check.mjs examples/ribbed-bracket.glb reports/glstage/local-asset
node --test .github/glstage/controls.test.mjs
```

Windows PowerShell:

```powershell
npm ci --prefix .github/glstage --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD/.github/glstage/.browsers"
node .github/glstage/node_modules/playwright/cli.js install chromium --only-shell
node .github/glstage/check.mjs examples/ribbed-bracket.glb reports/glstage/local-asset
node --test .github/glstage/controls.test.mjs
```

Choose a new output name instead of `local-asset` on reruns. Controls use a new
unique directory each time. The runner calls the installed CLI with the original
positional input and `--out` arguments, verifies saved evidence, then preserves
its exit code. The CLI can also be run directly, unchanged:

```sh
node .github/glstage/node_modules/glstage/bin/glstage.js examples/ribbed-bracket.glb --out reports/glstage/direct-cli
```

Installation and browser preparation require network access. The browser cache
must use the same `PLAYWRIGHT_BROWSERS_PATH` when installing and running. Asset
rendering is bounded to a loopback origin and package-owned resources; retained
reports record external requests. This does not claim that the machine's network
adapter was disabled. No API key, paid model service or LLM is used.

## Retained evidence and limits

Each gate invocation retains raw `stdout.json`, `stderr.log`, `process.json`
(actual command and exit), and native `report/report.json`, `report.html` and
`views/*.png` when rendering completes. Controls retain their generated input
copies and provenance manifest as well. CI uploads `reports/glstage/` with
`always()`, including setup logs when available, for 14 days even after failure.
Download and extract the complete artifact before opening HTML, keeping the
relative view paths together. Reports open offline.

This preview uses pinned headless Chromium with SwiftShader software rendering.
A pass establishes this one fixed scene loaded and captured seven views; it does
not establish intended appearance, physical GPU/device compatibility, animation
playback, or engine acceptance. Original static dimension/resource contracts
remain independently enforced by the Python workflow. Local reproduction is
not evidence that hosted pull-request CI ran; inspect the exact PR check runs.

## Closed-loop repair and 7-view PR comparison (`--repair-plan` + `glstage-diff`)

The Python [Static checks workflow](../.github/workflows/ci.yml) verifies
`gltf-shipgate check --repair-plan` offline against both `examples/ribbed-bracket.glb`
(pass, `needs_repair: false`) and `examples/synthetic-floating.glb` (expected fail,
emitting `repair-plan.json`), and exercises the closed-loop example under
[examples/repair-loop/](../examples/repair-loop/README.md):

- [run-repair-loop.py](../examples/repair-loop/run-repair-loop.py): offline demo
  that generates a synthetic broken GLB, captures `repair-plan.json` (exit `1`),
  applies the deterministic scene-root transform into a new GLB without mutating
  the input, and re-gates to exit `0`.
- [pr-gate.yml.example](../examples/repair-loop/pr-gate.yml.example): copyable
  GitHub Actions PR workflow template pairing `gltf-shipgate --repair-plan` with
  `glstage` and `glstage-diff` (`diff.json` + `pr-comment.md`, available in
  `glstage >= 0.1.0-preview.2`). The live `.github/workflows/glstage.yml` gate
  remains pinned to the published `v0.1.0-preview.1` release tarball until
  `v0.1.0-preview.2` is published.
