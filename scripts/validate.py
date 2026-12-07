"""Retain reproducible dual-version tests, packaging and isolated-wheel evidence.

Writes only to a new evidence directory, plus ignored build metadata in the
checkout. Network is used only to install fixed build dependencies.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def hashes(paths, base):
    return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python312", required=True)
    parser.add_argument("--python313", required=True)
    parser.add_argument("--evidence", required=True)
    args = parser.parse_args()
    evidence = Path(args.evidence).resolve()
    evidence.mkdir()
    temporary = evidence / "tmp"
    temporary.mkdir()
    outside = evidence / "outside-checkout"
    outside.mkdir()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               TMP=str(temporary), TEMP=str(temporary), PIP_CACHE_DIR=str(evidence / "pip-cache"),
               PIP_DISABLE_PIP_VERSION_CHECK="1")
    for variable in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(variable, None)
    commands = []

    def save(name, value):
        (evidence / name).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def run(name, argv, cwd=ROOT, expected=0):
        argv = list(map(str, argv))
        start = time.perf_counter()
        result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
        record = {"name": name, "argv": argv, "cwd": str(cwd), "exit_code": result.returncode,
                  "duration_seconds": round(time.perf_counter() - start, 6), "expected_exit": expected}
        commands.append(record)
        save("commands.json", commands)
        for kind in ("stdout", "stderr"):
            (evidence / f"{name}.{kind}.txt").write_text(getattr(result, kind), encoding="utf-8")
        print(json.dumps(record), flush=True)
        if result.returncode != expected:
            raise RuntimeError(f"{name}: expected exit {expected}, got {result.returncode}; see retained logs")
        return result.stdout

    inputs = [p for p in (ROOT / "examples").iterdir() if p.suffix in (".glb", ".json")]
    manifest = json.loads((ROOT / "docs/source-manifest.json").read_text(encoding="utf-8"))
    inputs += [ROOT / item["path"] for item in manifest["sources"]]
    inputs += [ROOT / item["license"] for item in manifest["sources"]]
    before = hashes(set(inputs), ROOT)
    save("inputs-before.json", before)
    for source in manifest["sources"]:
        assert before[source["path"]] == source["sha256"], source["path"]
        assert before[source["license"]] == source["license_sha256"], source["license"]

    versions = {"312": Path(args.python312).resolve(), "313": Path(args.python313).resolve()}
    for version, interpreter in versions.items():
        run("identity-" + version, [interpreter, "-B", "-c",
            f"import json,sys; assert sys.version_info[:2]==(3,{version[1:]}); print(json.dumps(dict(executable=sys.executable,version=sys.version)))"])
        run("tests-" + version, [interpreter, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"])

    def python_in(folder):
        return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    build_env = evidence / "build-env"
    run("create-build-env", [versions["312"], "-B", "-m", "venv", build_env])
    build_python = python_in(build_env)
    run("install-build-tools", [build_python, "-B", "-m", "pip", "install", "--no-compile", "--no-deps",
        "build==1.3.0", "setuptools==80.9.0", "wheel==0.45.1", "packaging==25.0", "pyproject_hooks==1.2.0", "colorama==0.4.6"])
    run("build-tool-versions", [build_python, "-B", "-m", "pip", "freeze", "--all"])
    dist = evidence / "dist"
    run("build", [build_python, "-B", "-m", "build", "--no-isolation", "--outdir", dist])
    wheel = next(dist.glob("*.whl"))
    save("distribution-hashes.json", hashes(dist.iterdir(), dist))
    with zipfile.ZipFile(wheel) as archive:
        contents = archive.namelist()
        save("wheel-contents.json", contents)
        for source in manifest["sources"]:
            assert hashlib.sha256(archive.read(source["path"])).hexdigest() == source["sha256"]
            assert archive.read(source["license"]) == (ROOT / source["license"]).read_bytes()
        assert any(name.endswith("/licenses/THIRD_PARTY_NOTICES.md") for name in contents)
        assert "gltf_shipgate/source-manifest.json" in contents
        assert not any(name.startswith("tests/") or name.startswith("examples/") for name in contents)

    for path in (ROOT / "examples").iterdir():
        if path.suffix in (".glb", ".json"):
            shutil.copyfile(path, outside / path.name)
    real_wrong = json.loads((outside / "ribbed-bracket.contract.json").read_text(encoding="utf-8"))
    real_wrong["dimensions_m"]["expected"] = [v / 1000 for v in real_wrong["dimensions_m"]["expected"]]
    (outside / "cad-1000x.contract.json").write_text(json.dumps(real_wrong), encoding="utf-8")
    (outside / "malformed.glb").write_bytes(b"glTF")
    outside_inputs = [p for p in outside.iterdir() if p.is_file()]
    external_before = hashes(outside_inputs, outside)
    save("outside-inputs-before.json", external_before)
    cases = [
        ("real-cad-pass", "ribbed-bracket.glb", "ribbed-bracket.contract.json", 0),
        ("real-cad-dimension-fail", "ribbed-bracket.glb", "cad-1000x.contract.json", 1),
        ("box-pass", "synthetic-box.glb", "box.contract.json", 0),
        ("box-dimension-fail", "synthetic-box.glb", "1000x-mismatch.contract.json", 1),
        ("floating", "synthetic-floating.glb", "box.contract.json", 1),
        ("budget", "synthetic-box.glb", "over-budget.contract.json", 1),
        ("unsupported", "synthetic-unsupported.glb", "box.contract.json", 2),
        ("malformed", "malformed.glb", "box.contract.json", 2),
    ]
    isolated_results = []
    for version, interpreter in versions.items():
        install_env = evidence / ("installed-" + version)
        run("create-installed-env-" + version, [interpreter, "-B", "-m", "venv", install_env])
        installed = python_in(install_env)
        run("install-wheel-" + version, [installed, "-B", "-m", "pip", "install", "--no-index", "--no-deps", "--no-compile", wheel])
        identity = run("installed-identity-" + version, [installed, "-I", "-B", "-c",
            "import json,sys; from pathlib import Path; import gltf_shipgate.cli; "
            "modules={n:m.__file__ for n,m in sys.modules.items() if n.startswith('gltf_shipgate') and hasattr(m,'__file__')}; "
            "assert all(Path(p).resolve().is_relative_to(Path(sys.prefix).resolve()) for p in modules.values()); "
            "print(json.dumps(dict(executable=sys.executable,prefix=sys.prefix,modules=modules,sys_path=sys.path),indent=2))"], outside)
        assert str(ROOT).lower() not in identity.lower()
        for name, asset, policy, expected in cases:
            output = "report-" + version + "-" + name
            command = [installed, "-I", "-B", "-m", "gltf_shipgate", "check", asset, "--contract", policy, "--out", output]
            stdout = run(version + "-" + name, command, outside, expected)
            report = json.loads(stdout)
            assert report["exit_code"] == expected
            assert report["status"] == {0: "pass", 1: "fail", 2: "unable"}[expected]
            assert stdout == (outside / output / "report.json").read_text(encoding="utf-8")
            assert str(ROOT).lower() not in stdout.lower() and str(evidence).lower() not in stdout.lower()
            if expected == 2:
                assert report["measurements"] is None and report["checks"] == []
            else:
                assert report["asset_sha256"] == external_before[asset]
                assert any(c["status"] == "fail" for c in report["checks"]) == (expected == 1)
            isolated_results.append({"python": version, "case": name, "exit_code": expected, "status": report["status"]})
            if name == "real-cad-pass":
                repeated = run(version + "-deterministic-repeat", command[:-2], outside)
                assert repeated == stdout
                saved = hashes((outside / output).iterdir(), outside / output)
                run(version + "-existing-output", command, outside, 2)
                assert hashes((outside / output).iterdir(), outside / output) == saved

    after = hashes(set(inputs), ROOT)
    external_after = hashes(outside_inputs, outside)
    save("inputs-after.json", after)
    save("outside-inputs-after.json", external_after)
    assert before == after and external_before == external_after
    save("summary.json", {"status": "pass", "tests": ["Python 3.12 full suite", "Python 3.13 full suite"],
        "isolated_installed_wheel_cases": isolated_results, "source_inputs_unchanged": True,
        "outside_inputs_unchanged": True, "engine_import": "not_run", "hosted_ci": "not_run"})
    print("Validation complete; source and outside input hashes unchanged.", flush=True)


if __name__ == "__main__":
    main()
