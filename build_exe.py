# -*- coding: utf-8 -*-
"""Build standalone Windows bundle (PyInstaller --onedir) for AI Video Studio.

Outputs:
    dist/AI_Video_Studio/AI_Video_Studio.exe
    dist/AI_Video_Studio/<runtime assets & python engines>
    dist/AI_Video_Studio/version-info.json
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_ROOT = ROOT / "dist"
APP_NAME = "AI_Video_Studio"
BUNDLE_DIR = DIST_ROOT / APP_NAME
ICON_PNG = ROOT / "engine" / "assets" / "app_icon_512.png"
ICON_ICO = ROOT / "engine" / "assets" / "app_icon.ico"

COLLECT_ALL_PACKAGES = [
    "imageio_ffmpeg",
    "playwright",
    "piper_tts",
    "sea_g2p",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "vieneu",
    "vieneu_utils",
    "_soundfile_data",
    "soundfile",
    "kaldi_native_fbank",
    "tokenizers",
    "huggingface_hub",
    "av",
    "certifi",
    "soxr",
    "librosa",
]

HIDDEN_IMPORTS = [
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageFont",
    "PIL.ImageFilter",
    "PIL.ImageOps",
    "PIL.ImageChops",
    "cv2",
    "numpy",
    "scipy",
    "scipy.io",
    "scipy.io.wavfile",
    "scipy.signal",
    "scipy.ndimage",
    "skimage",
    "skimage.morphology",
    "skimage.measure",
    "skimage.transform",
    "skimage.color",
    "qrcode",
    "yaml",
    "requests",
    "aiohttp",
    "tqdm",
    "wave",
    "runpy",
    "difflib",
    "unicodedata",
    "http.cookies",
    "http.server",
    "concurrent.futures",
    "ctypes",
    "multiprocessing",
    "sqlite3",
    "xml.etree.ElementTree",
    "elevenlabs_tts",
]

EXCLUDE_MODULES = [
    "gradio",
    "gradio_client",
    "matplotlib",
    "tkinter",
    "pytest",
    "IPython",
    "notebook",
    "torch",
    "torchaudio",
    "torchvision",
    "tensorflow",
]

COPY_DIRS = [
    "web/src",
    "engine",
    "ke_chuyen",
    "anime",
    "tong_tai",
    "phim_hay_engine",
    "truong_data",
]

COPY_FILES = [
    "KICH_BAN_MAU.txt",
    "KICH_BAN_TRUONG_MAU.txt",
    "README.md",
]

IGNORE_NAMES = {
    "__pycache__",
    "_tam",
    "local_data",
    ".DS_Store",
    "Thumbs.db",
}


def generate_ico() -> Path:
    from PIL import Image

    if not ICON_PNG.is_file():
        raise FileNotFoundError(f"Missing icon PNG: {ICON_PNG}")
    im = Image.open(ICON_PNG).convert("RGBA")
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    im.save(ICON_ICO, format="ICO", sizes=sizes)
    print(f"[build] Generated icon: {ICON_ICO}", flush=True)
    return ICON_ICO


def clean_playwright_browsers() -> None:
    """Ensure no huge Chromium download inside site-packages is bundled."""
    spec = importlib.util.find_spec("playwright")
    if not spec or not spec.origin:
        return
    local_browsers = Path(spec.origin).resolve().parent / "driver" / "package" / ".local-browsers"
    if local_browsers.is_dir():
        print(f"[build] Removing bundled Playwright browsers cache: {local_browsers}", flush=True)
        shutil.rmtree(local_browsers, ignore_errors=True)


def _ignore_copy(_src: str, names: list[str]) -> set[str]:
    out = set()
    for n in names:
        if n in IGNORE_NAMES or n.endswith((".pyc", ".pyo")):
            out.add(n)
    return out


def copy_runtime_assets() -> None:
    if not BUNDLE_DIR.is_dir():
        raise RuntimeError(f"Expected PyInstaller output directory missing: {BUNDLE_DIR}")
    for rel in COPY_DIRS:
        src = ROOT / rel
        if not src.is_dir():
            print(f"[build] Skip missing dir: {rel}", flush=True)
            continue
        dst = BUNDLE_DIR / rel
        if dst.exists():
            shutil.rmtree(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst, ignore=_ignore_copy)
        print(f"[build] Copied dir: {rel}", flush=True)
    for rel in COPY_FILES:
        src = ROOT / rel
        if src.is_file():
            dst = BUNDLE_DIR / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            print(f"[build] Copied file: {rel}", flush=True)


def write_version_info(version: str) -> None:
    sha = os.environ.get("GITHUB_SHA", "").strip()
    if not sha:
        try:
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(ROOT), text=True).strip()
        except Exception:
            sha = "local"
    info = {
        "name": "AI Video Studio",
        "version": version,
        "commitSha": sha,
        "builtAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    out = BUNDLE_DIR / "version-info.json"
    out.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[build] Wrote {out}", flush=True)


def run_pyinstaller(ico_path: Path) -> None:
    import PyInstaller.__main__

    engine_dir = str(ROOT / "engine")
    args = [
        "--noconfirm",
        "--clean",
        "--onedir",
        "--console",
        "--name", APP_NAME,
        "--icon", str(ico_path),
        "--paths", str(ROOT),
        "--paths", engine_dir,
    ]

    for pkg in COLLECT_ALL_PACKAGES:
        if importlib.util.find_spec(pkg) is not None:
            args.extend(["--collect-all", pkg])
            print(f"[build] --collect-all {pkg}", flush=True)
        else:
            print(f"[build] Skip missing package for --collect-all: {pkg}", flush=True)

    for mod in HIDDEN_IMPORTS:
        top = mod.split(".", 1)[0]
        if importlib.util.find_spec(top) is not None:
            args.extend(["--hidden-import", mod])

    for ex in EXCLUDE_MODULES:
        args.extend(["--exclude-module", ex])

    args.append(str(ROOT / "local_server.py"))
    print("[build] Running PyInstaller...", flush=True)
    PyInstaller.__main__.run(args)


def main() -> None:
    version = os.environ.get("APP_VERSION", "1.0.0").strip().lstrip("v") or "1.0.0"
    print(f"[build] AI Video Studio v{version} (Python {sys.version.split()[0]})", flush=True)
    ico_path = generate_ico()
    clean_playwright_browsers()
    run_pyinstaller(ico_path)
    copy_runtime_assets()
    write_version_info(version)
    exe_path = BUNDLE_DIR / f"{APP_NAME}.exe"
    if not exe_path.is_file():
        raise RuntimeError(f"Build completed but EXE not found: {exe_path}")
    total_mb = sum(f.stat().st_size for f in BUNDLE_DIR.rglob("*") if f.is_file()) / (1024 * 1024)
    print(f"[build] SUCCESS: {exe_path} (bundle {total_mb:.1f} MB)", flush=True)


if __name__ == "__main__":
    main()
