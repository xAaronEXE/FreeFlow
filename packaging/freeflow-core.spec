# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the FreeFlow Electron backend (one-folder build).
# Run from the FreeFlow folder with:
#   .venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\freeflow-core.spec

from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

SPEC_DIR = Path(SPECPATH).resolve()
PROJECT_ROOT = SPEC_DIR.parent
block_cipher = None

datas = []
binaries = []
hiddenimports = []

packages = [
    "faster_whisper",
    "ctranslate2",
    "tokenizers",
    "onnxruntime",
    "av",
    "sounddevice",
    "websockets",
    "keyboard" if sys.platform == "win32" else "pynput",
    "huggingface_hub",
    "numpy",
    "cffi",
]

for pkg in packages:
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception as exc:  # pragma: no cover - build-time diagnostics
        print(f"collect_all({pkg}) skipped: {exc}")

# PyInstaller does not always detect the PortAudio DLL that sounddevice bundles.
for pkg in ("sounddevice", "ctranslate2"):
    try:
        binaries += collect_dynamic_libs(pkg)
    except Exception:
        pass

hiddenimports += [
    "freeflow",
    "freeflow.bridge",
    "freeflow.asr",
    "freeflow.asr.local",
    "freeflow.asr.ws",
    "anyio",
]

a = Analysis(
    [str(SPEC_DIR / "freeflow_core.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "_tkinter",
        "pystray",
        "PIL",
        "matplotlib",
        "pytest",
        "pip",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="freeflow-core",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # Identify the engine as FreeFlow. Unsigned PyInstaller bootloaders without
    # version metadata are more likely to trip antivirus ML heuristics.
    icon=str(PROJECT_ROOT / "desktop" / "assets" / "icon.ico") if sys.platform == "win32" else None,
    version=str(SPEC_DIR / "version_info.txt") if sys.platform == "win32" else None,
    manifest=str(SPEC_DIR / "freeflow-core.manifest") if sys.platform == "win32" else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="freeflow-core",
)
