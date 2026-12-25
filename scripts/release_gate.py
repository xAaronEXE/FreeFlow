"""One-command release gate for FreeFlow.

Runs every check and build step needed before a release:

  1. version agreement across source and packaging files
  2. Python compile check
  3. Python unit tests
  4. JavaScript syntax checks
  5. desktop backend lifecycle check (no Electron window)
  6. PyInstaller core build (desktop/scripts/build-core.js)
  7. NSIS installer build with electron-builder (temp output folder)
  8. offscreen packaged smoke run with a seeded temporary FREEFLOW_HOME
  9. copy the installer and blockmap to desktop/release, print SHA-256
 10. Windows Defender folder scans (when MpCmdRun is available)

Usage:
  .venv\\Scripts\\python.exe scripts\\release_gate.py
  .venv\\Scripts\\python.exe scripts\\release_gate.py --skip-defender
  .venv\\Scripts\\python.exe scripts\\release_gate.py --skip-installer --skip-smoke

Exit code 0 means every step passed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "desktop"
PY = ROOT / ".venv" / "Scripts" / "python.exe"
if not PY.exists():
    PY = Path(sys.executable)

DEFENDER = Path("/ProgramData/Microsoft/Windows Defender/Platform/CurrentVersion/MpCmdRun.exe")


def run(cmd, cwd=ROOT, env=None, timeout=1800, label=""):
    print(f"\n==> {label or ' '.join(str(c) for c in cmd)}", flush=True)
    started = time.time()
    proc = subprocess.run(
        [str(c) for c in cmd],
        cwd=str(cwd),
        env=env,
        timeout=timeout,
    )
    print(f"<== exit {proc.returncode} ({time.time() - started:.1f}s)", flush=True)
    if proc.returncode != 0:
        raise SystemExit(f"FAILED: {label or cmd[0]} (exit {proc.returncode})")
    return proc


def step_versions():
    init_text = (ROOT / "freeflow" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', init_text)
    if not match:
        raise SystemExit("FAILED: version not found in freeflow/__init__.py")
    version = match.group(1)

    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    package = json.loads((DESKTOP / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((DESKTOP / "package-lock.json").read_text(encoding="utf-8"))
    info = (ROOT / "packaging" / "version_info.txt").read_text(encoding="utf-8")

    problems = []
    if f'version = "{version}"' not in pyproject:
        problems.append("pyproject.toml version")
    if package.get("version") != version:
        problems.append("desktop/package.json version")
    if lock.get("version") != version or lock.get("packages", {}).get("", {}).get("version") != version:
        problems.append("desktop/package-lock.json version")
    if f"StringStruct('FileVersion', '{version}')" not in info or f"StringStruct('ProductVersion', '{version}')" not in info:
        problems.append("packaging/version_info.txt version")
    major, minor, patch = (int(part) for part in version.split("."))
    if f"filevers=({major}, {minor}, {patch}, 0)" not in info or f"prodvers=({major}, {minor}, {patch}, 0)" not in info:
        problems.append("packaging/version_info.txt filevers/prodvers")
    if problems:
        raise SystemExit("FAILED: version mismatch in " + ", ".join(problems))
    print(f"==> versions agree: {version}", flush=True)
    return version


def step_compile():
    files = list((ROOT / "freeflow").rglob("*.py")) + list((ROOT / "tests").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
    run([PY, "-m", "py_compile", *files], label=f"py_compile ({len(files)} files)")


def step_tests(attempts=2):
    print("\n==> Python unit tests", flush=True)
    for attempt in range(1, attempts + 1):
        started = time.time()
        proc = subprocess.run([str(PY), "-m", "unittest", "discover", "-s", "tests"], cwd=str(ROOT))
        print(f"<== exit {proc.returncode} ({time.time() - started:.1f}s)", flush=True)
        if proc.returncode == 0:
            return
        # On Windows, native audio/model DLLs can fault while the interpreter shuts down
        # after unittest already printed OK. Retry once only for such fatal exit codes.
        unsigned = proc.returncode & 0xFFFFFFFF
        if attempt < attempts and unsigned >= 0xC0000000:
            print(f"==> test process ended with Windows status 0x{unsigned:08X} during teardown; retrying once", flush=True)
            time.sleep(1)
            continue
        raise SystemExit(f"FAILED: Python unit tests (exit {proc.returncode})")


def step_js():
    js_files = list((DESKTOP / "src").glob("*.js")) + list((DESKTOP / "renderer").glob("*.js"))
    node = shutil.which("node")
    if not node:
        raise SystemExit("FAILED: node not found on PATH")
    for path in js_files:
        run([node, "--check", str(path)], label=f"node --check {path.relative_to(ROOT)}")


def step_backend():
    node = shutil.which("node")
    if not node:
        raise SystemExit("FAILED: node not found on PATH")
    run([node, "scripts/check-backend.js"], cwd=DESKTOP, label="desktop backend lifecycle check")


def step_updater():
    node = shutil.which("node")
    if not node:
        raise SystemExit("FAILED: node not found on PATH")
    run([node, "scripts/check-updater.js"], cwd=DESKTOP, label="desktop updater version/channel check")


def run_build_env():
    env = os.environ.copy()
    env["CSC_IDENTITY_AUTO_DISCOVERY"] = "false"
    return env


def step_core():
    node = shutil.which("node")
    if not node:
        raise SystemExit("FAILED: node not found on PATH")
    run([node, "scripts/build-core.js"], cwd=DESKTOP, label="PyInstaller core build")


def step_installer(version, build_out):
    builder = DESKTOP / "node_modules" / ".bin" / ("electron-builder.cmd" if os.name == "nt" else "electron-builder")
    if not builder.exists():
        raise SystemExit(f"FAILED: electron-builder not found at {builder}. Run install.cmd first.")
    if build_out.exists():
        shutil.rmtree(build_out)
    # electron-builder needs the unpacked app and NSIS files in this temp output folder.
    run(
        [builder, "--win", "nsis", f"-c.directories.output={build_out.as_posix()}"],
        cwd=DESKTOP,
        env=run_build_env(),
        label=f"electron-builder NSIS {version} -> {build_out}",
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def step_smoke(build_out, version):
    exe = build_out / "win-unpacked" / "FreeFlow.exe"
    if not exe.exists():
        raise SystemExit(f"FAILED: packaged app not found at {exe}")
    temp_root = Path(tempfile.gettempdir())
    home = temp_root / f"ff_release_smoke_home_{version}"
    shots = temp_root / f"ff_release_smoke_shots_{version}"
    for folder in (home, shots):
        if folder.exists():
            shutil.rmtree(folder)
    run([PY, str(ROOT / "scripts" / "seed_ui_smoke.py"), str(home)], label="seed smoke history")
    env = os.environ.copy()
    env["FREEFLOW_HOME"] = str(home)
    env["FREEFLOW_SMOKE_DIR"] = str(shots)
    run([str(exe), "--smoke"], cwd=exe.parent, env=env, label="packaged offscreen smoke run")
    result_path = shots / "smoke-result.json"
    if not result_path.exists():
        raise SystemExit(f"FAILED: packaged smoke did not write {result_path}")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    if not result.get("ok"):
        raise SystemExit(f"FAILED: packaged smoke reported an error: {json.dumps(result.get('error') or result)[:500]}")
    print(f"==> packaged smoke OK (installer {version}, {result.get('checks', {}).get('version', '')})", flush=True)
    return result


def step_publish_files(version, build_out):
    release_dir = DESKTOP / "release"
    release_dir.mkdir(parents=True, exist_ok=True)
    installer = build_out / f"FreeFlow-Setup-{version}.exe"
    if not installer.exists():
        raise SystemExit(f"FAILED: installer not found at {installer}")
    target = release_dir / installer.name
    blockmap = build_out / f"FreeFlow-Setup-{version}.exe.blockmap"
    shutil.copy2(installer, target)
    if blockmap.exists():
        shutil.copy2(blockmap, release_dir / blockmap.name)
    digest = sha256(target)
    print(f"==> installer: {target}", flush=True)
    print(f"==> size: {target.stat().st_size:,} bytes", flush=True)
    print(f"==> SHA-256: {digest}", flush=True)
    return target, digest


def step_defender(installer: Path | None, build_out: Path):
    if os.name != "nt" or not DEFENDER.exists():
        print("==> Defender scan skipped (MpCmdRun not found)", flush=True)
        return
    scan_dir = None
    folders = []
    core = ROOT / "dist-core" / "freeflow-core"
    if core.exists():
        folders.append(core)
    unpacked = build_out / "win-unpacked"
    if unpacked.exists():
        folders.append(unpacked)
    if installer is not None and installer.exists():
        scan_dir = Path(tempfile.gettempdir()) / "ff_release_installer_scan"
        if scan_dir.exists():
            shutil.rmtree(scan_dir)
        scan_dir.mkdir(parents=True)
        shutil.copy2(installer, scan_dir / installer.name)
        folders.append(scan_dir)
    if not folders:
        print("==> Defender scan skipped (no build folders)", flush=True)
        return
    try:
        for folder in folders:
            proc = subprocess.run(
                [str(DEFENDER), "-Scan", "-ScanType", "3", "-File", str(folder), "-DisableRemediation"],
                capture_output=True,
                text=True,
                timeout=1800,
            )
            output = (proc.stdout + "\n" + proc.stderr).strip()
            tail = "\n".join(output.splitlines()[-4:])
            print(f"==> Defender scan {folder}: exit {proc.returncode}\n{tail}", flush=True)
            if proc.returncode != 0:
                raise SystemExit(f"FAILED: Defender scan of {folder} returned {proc.returncode}")
    finally:
        if scan_dir is not None and scan_dir.exists():
            shutil.rmtree(scan_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="FreeFlow release gate")
    parser.add_argument("--skip-defender", action="store_true", help="skip Windows Defender folder scans")
    parser.add_argument("--skip-installer", action="store_true", help="skip core/installer build and packaged smoke")
    parser.add_argument("--skip-smoke", action="store_true", help="skip the packaged smoke run")
    args = parser.parse_args()

    version = step_versions()
    step_compile()
    step_tests()
    step_js()
    step_backend()
    step_updater()

    target = None
    digest = ""
    build_out = Path(tempfile.gettempdir()) / f"ff_release_build_{version}"
    if not args.skip_installer:
        step_core()
        step_installer(version, build_out)
        if not args.skip_smoke:
            step_smoke(build_out, version)
        installer = build_out / f"FreeFlow-Setup-{version}.exe"
        if not args.skip_defender:
            step_defender(installer, build_out)
        target, digest = step_publish_files(version, build_out)

    print("\nRELEASE GATE OK")
    print(f"version: {version}")
    if target is not None:
        print(f"installer: {target}")
        print(f"sha256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
