# Contributing

Use Python 3.11+ and run `python -B -m unittest discover -s tests -v`.
Add a failing test before changing behavior. Keep contract changes explicit and
versioned; do not silently reinterpret units, axes, selected scenes or estimates.

Do not edit `_vendor` opportunistically. A source update must identify the
immutable upstream revision, preserve complete MIT notices, refresh every hash
in `docs/source-manifest.json` and the packaged manifest, and re-run both parser
composition and installed-wheel checks. Intentional changes require a documented
patch; current vendor files are byte-for-byte copies.

Use synthetic or redistributable assets. Describe their provenance truthfully.
Never attach customer assets, absolute machine paths, credentials or private
metadata to public reports. A screenshot alone does not establish a CLI pass.

Build with `python -m build` in a dedicated environment. The optional
`scripts/validate.py` records dual-version tests and isolated wheel installation.
Generated environments, caches and local machine-path logs belong outside Git.
The workflow runs the tests, distribution builds and an installed-wheel CAD
example on Ubuntu with Python 3.11/3.12/3.13. Keep local verification and actual
hosted CI evidence distinct; see [the validation record](docs/validation.md).
