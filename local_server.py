# -*- coding: utf-8 -*-
"""AI Video Studio — Standalone Local Web App Server (Windows / Linux / macOS).

Chạy trực tiếp trên máy tính cá nhân không cần Cloudflare hay GitHub Actions.
Toàn bộ dữ liệu render, cache mô hình, và file tạm được lưu trong `local_data/`
ngay cạnh file này (giữ sạch ổ C:).

Khởi động:
    python local_server.py --open
Mở trình duyệt tại:
    http://127.0.0.1:8788
"""
from __future__ import annotations

import os
import runpy
import sys


def _maybe_dispatch_embedded_python() -> None:
    """When frozen (AI_Video_Studio.exe), act as an embedded Python interpreter
    so child workers spawned via sys.executable run .py scripts or -c code
    instead of launching another copy of the web server."""
    if len(sys.argv) <= 1:
        return
    flags = {"-u", "-B", "-s", "-S", "-E", "-I"}
    idx = 1
    while idx < len(sys.argv) and sys.argv[idx] in flags:
        idx += 1
    if idx >= len(sys.argv):
        return
    token = sys.argv[idx]
    if token == "-c" and idx + 1 < len(sys.argv):
        code = sys.argv[idx + 1]
        sys.argv = ["-c", *sys.argv[idx + 2 :]]
        for _stream in (sys.stdout, sys.stderr):
            if _stream is not None and hasattr(_stream, "reconfigure"):
                try:
                    _stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass
        exec(compile(code, "<string>", "exec"), {"__name__": "__main__"})
        raise SystemExit(0)
    if token.endswith(".py") and os.path.isfile(token):
        for _stream in (sys.stdout, sys.stderr):
            if _stream is not None and hasattr(_stream, "reconfigure"):
                try:
                    _stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass
        script_path = os.path.abspath(token)
        script_dir = os.path.dirname(script_path)
        if script_dir and script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        sys.argv = [script_path, *sys.argv[idx + 1 :]]
        runpy.run_path(script_path, run_name="__main__")
        raise SystemExit(0)


_maybe_dispatch_embedded_python()

import argparse
import base64
import hashlib
import json
import mimetypes
import random
import re
import shutil
import socket
import string
import subprocess
import threading
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

if getattr(sys, "frozen", False):
    _exe_dir = Path(sys.executable).resolve().parent
    _mei_dir = Path(getattr(sys, "_MEIPASS", _exe_dir)).resolve()
    ROOT = _exe_dir if (_exe_dir / "web" / "src").is_dir() else _mei_dir
else:
    ROOT = Path(__file__).resolve().parent

WEB_SRC = ROOT / "web" / "src"
ENGINE_DIR = ROOT / "engine"
ASSETS_DIR = ENGINE_DIR / "assets"
PH_ENGINE = ROOT / "phim_hay_engine" / "phim3"
PH_USER_DIR = ROOT / "phim_hay" / "nhan_vat"


def _resolve_data_dir(root: Path) -> Path:
    env_dir = os.environ.get("STUDIO_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).resolve()
    if os.name == "nt" and str(root).upper().startswith("C:") and Path("D:/").exists():
        cand = Path("D:/AI_Video_Studio_Data")
        try:
            cand.mkdir(parents=True, exist_ok=True)
            return cand.resolve()
        except OSError:
            pass
    local_cand = root / "local_data"
    try:
        local_cand.mkdir(parents=True, exist_ok=True)
        return local_cand.resolve()
    except OSError:
        fallback = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "AI_Video_Studio_Data"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback.resolve()


# Toàn bộ dữ liệu nặng đặt trong thư mục dự án (ưu tiên ổ D: nếu app cài trên ổ C:)
DATA_DIR = _resolve_data_dir(ROOT)
BIN_DIR = DATA_DIR / "bin"
RENDERS_DIR = DATA_DIR / "renders"
NGHETHU_DIR = DATA_DIR / "nghe_thu"
TTS_CACHE_DIR = DATA_DIR / "tts_preview_cache"
PH_DATA_DIR = DATA_DIR / "ph_data"
HF_CACHE_DIR = DATA_DIR / "hf_cache"
VIENEU_CACHE_DIR = DATA_DIR / "vieneu_cache"
TMP_DIR = DATA_DIR / "tmp"

for _d in (DATA_DIR, BIN_DIR, RENDERS_DIR, NGHETHU_DIR, TTS_CACHE_DIR, PH_DATA_DIR, HF_CACHE_DIR, VIENEU_CACHE_DIR, TMP_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def ensure_ffmpeg_on_path() -> str:
    """Ensure `ffmpeg` is directly callable on PATH, using bundled imageio_ffmpeg if missing."""
    bin_str = str(BIN_DIR)
    cur_path = os.environ.get("PATH", "")
    parts = [p for p in cur_path.split(os.pathsep) if p]
    if bin_str not in parts:
        os.environ["PATH"] = bin_str + (os.pathsep + cur_path if cur_path else "")
    found = shutil.which("ffmpeg")
    if not found:
        try:
            import imageio_ffmpeg

            src = Path(imageio_ffmpeg.get_ffmpeg_exe())
            if src.is_file():
                dst = BIN_DIR / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
                if (not dst.is_file()) or (dst.stat().st_size != src.stat().st_size):
                    shutil.copy2(src, dst)
                    if os.name != "nt":
                        os.chmod(dst, 0o755)
        except Exception:
            pass
        found = shutil.which("ffmpeg")
    if found:
        os.environ.setdefault("FFMPEG", found)
    return found or ""


FFMPEG_EXE = ensure_ffmpeg_on_path()

if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))
import elevenlabs_tts as EL  # noqa: E402

PH_POSES = ["bình thường", "vẫy tay", "chỉ tay", "tức giận", "lo lắng", "ngạc nhiên", "cười", "điện thoại", "suy nghĩ"]
PH_MOTIONS = ["nhẹ nhàng", "gật đầu", "lắc đầu", "nghiêng đầu", "giật mình", "nhún vai", "cúi đầu", "nhấn mạnh"]
PH_SCENES = [
    "Sân bay B7", "Sân nhà", "Phòng khách", "Bếp nhà", "Phòng ngủ", "Băng chuyền hành lý", "Máy bay",
    "Đại học", "Lớp học", "Thư viện", "Ký túc xá", "Văn phòng du học", "Căng tin", "Chợ đêm",
    "Nhà hàng", "Bếp nhà hàng", "Cửa hàng tiện lợi", "Tàu điện", "Đường phố", "Bệnh viện",
    "Ngân hàng", "Công viên", "Đón taxi", "Lễ tốt nghiệp", "Chợ Tết",
]

VIENEU_FALLBACK_VOICES = [
    "Hải Đăng", "Quốc Tuấn", "Phạm Tuyên", "Xuân Vĩnh", "Thiện Minh", "Thanh Bình",
    "Minh Đức", "Thiền Tâm Đức", "Adam bựa", "Đoan Trang", "Ngọc Huyền", "Trúc Ly",
    "Ngọc Linh", "Quỳnh Anh", "Mai Anh",
]

APP_PASSWORD = os.environ.get("APP_PASSWORD", "").strip()
GIU_NGAY = 2
RENDER_POOL = ThreadPoolExecutor(max_workers=1)
BG_POOL = ThreadPoolExecutor(max_workers=2)
JOBS_LOCK = threading.Lock()
JOBS: dict[str, dict] = {}
KHO_PENDING_LOCK = threading.Lock()
KHO_PENDING_COUNT = 0
NT_RUNNING = False


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def make_job_id(prefix: str = "") -> str:
    alphabet = string.ascii_lowercase + string.digits
    raw = hex(int(time.time() * 1000))[2:] + "".join(random.choice(alphabet) for _ in range(4))
    return f"{prefix}{raw}"


def slug_vi(name: str) -> str:
    s = unicodedata.normalize("NFD", str(name or "").replace("đ", "d").replace("Đ", "D"))
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s.encode("ascii", "ignore").decode()).strip("_").lower()
    return s[:40] or "nhan_vat"


def safe_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", str(name or ""))


def child_env(extra: dict | None = None) -> dict:
    ff = ensure_ffmpeg_on_path() or shutil.which("ffmpeg") or FFMPEG_EXE
    env = dict(os.environ)
    env.update({
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "TEMP": str(TMP_DIR),
        "TMP": str(TMP_DIR),
        "TMPDIR": str(TMP_DIR),
        "HF_HOME": str(HF_CACHE_DIR),
        "HUGGINGFACE_HUB_CACHE": str(HF_CACHE_DIR / "hub"),
        "VIENEU_CACHE_DIR": str(VIENEU_CACHE_DIR),
        "PHIM3_HOME": str(PH_DATA_DIR),
    })
    if ff and "FFMPEG" not in env:
        env["FFMPEG"] = ff
    if extra:
        env.update(extra)
    return env


def sync_ph_user_chars() -> None:
    dst = PH_DATA_DIR / "nhan_vat"
    dst.mkdir(parents=True, exist_ok=True)
    if PH_USER_DIR.is_dir():
        for item in PH_USER_DIR.iterdir():
            target = dst / item.name
            if item.is_file():
                shutil.copy2(item, target)


def load_html_page(filename: str, inject_dh: bool = False) -> bytes:
    html = (WEB_SRC / filename).read_text(encoding="utf-8")
    chung = (WEB_SRC / "chung.html").read_text(encoding="utf-8")
    sua_canh = (WEB_SRC / "sua_canh.html").read_text(encoding="utf-8")
    if inject_dh:
        html = html.replace("<style>", "<script>window.DH=1</script><style>", 1)
    html = re.sub(r"(</body>\s*)?</html>\s*$", lambda _: chung + sua_canh + "</body></html>", html, flags=re.I)
    return html.encode("utf-8")


# -------------------- Phim Hay catalog --------------------
def ph_user_list() -> list[dict]:
    p = PH_USER_DIR / "nhan_vat.json"
    if not p.is_file():
        return []
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def ph_save_user(items: list[dict]) -> None:
    PH_USER_DIR.mkdir(parents=True, exist_ok=True)
    (PH_USER_DIR / "nhan_vat.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    sync_ph_user_chars()


def ph_catalog() -> tuple[dict, list[dict], list[str]]:
    base = json.loads((PH_ENGINE / "nhan_vat.json").read_text(encoding="utf-8-sig"))
    voices = [g["vieneu"] for g in base["giong"]]
    seen = set()
    items = []
    for nv in base["nhan_vat"]:
        items.append({**nv, "tu_them": False})
    for nv in ph_user_list():
        if nv and nv.get("ten") and nv.get("anh") and isinstance(nv.get("mieng"), list) and len(nv["mieng"]) == 9:
            items.append({**nv, "tu_them": True})

    def v_index(g):
        if isinstance(g, str):
            low = g.lower()
            for i, v in enumerate(voices):
                if v.lower() == low:
                    return i
            return 0
        try:
            return max(0, min(int(g), len(voices) - 1))
        except Exception:
            return 0

    out = []
    for nv in items:
        if nv["ten"] in seen:
            continue
        seen.add(nv["ten"])
        out.append({**nv, "giong": v_index(nv.get("giong", 0))})
    return base, out, voices


# -------------------- Local render queue --------------------
def _run_render_task(loai: str, job_id: str, job_obj: dict) -> None:
    key = f"{loai}-{job_id}"
    out_dir = RENDERS_DIR / key
    out_dir.mkdir(parents=True, exist_ok=True)
    job_file = out_dir / "job.json"
    job_file.write_text(json.dumps(job_obj, ensure_ascii=False), encoding="utf-8")
    log_path = out_dir / "render.log"

    with JOBS_LOCK:
        JOBS[key] = {
            "state": "dang",
            "since": utc_iso(),
            "error": "",
            "last_log": "Đang khởi động máy dựng...",
        }

    py = sys.executable
    if loai == "job":
        cmd = [py, "-u", str(ROOT / "engine" / "lam_video.py"), str(job_file), str(out_dir)]
        cwd = str(ROOT)
    elif loai == "kc":
        cmd = [py, "-u", str(ROOT / "ke_chuyen" / "dung_phim.py"), str(job_file), str(out_dir)]
        cwd = str(ROOT)
    elif loai == "am":
        cmd = [py, "-u", str(ROOT / "anime" / "lam_phim.py"), str(job_file), str(out_dir)]
        cwd = str(ROOT)
    elif loai == "kt":
        cmd = [py, "-u", str(ROOT / "tong_tai" / "lam_phim.py"), str(job_file), str(out_dir)]
        cwd = str(ROOT)
    elif loai == "ph":
        sync_ph_user_chars()
        cmd = [py, "-u", str(PH_ENGINE / "chay_web.py"), str(job_file), str(out_dir)]
        cwd = str(PH_ENGINE)
    else:
        with JOBS_LOCK:
            JOBS[key] = {"state": "loi", "error": f"Loại việc không hợp lệ: {loai}"}
        return

    extra_env = {"SO_LUOT": "2"} if loai in ("am", "kt") else {}
    rc = 1
    try:
        with open(log_path, "w", encoding="utf-8", errors="replace") as lf:
            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                env=child_env(extra_env),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                lf.write(line)
                lf.flush()
                clean = line.strip()
                if clean:
                    with JOBS_LOCK:
                        if key in JOBS:
                            JOBS[key]["last_log"] = clean[:180]
            rc = proc.wait()
    except Exception as e:
        traceback.print_exc()
        err_msg = str(e)[:400]
        (out_dir / "info.json").write_text(json.dumps({"ok": False, "error": err_msg}, ensure_ascii=False), encoding="utf-8")
        with JOBS_LOCK:
            JOBS[key] = {"state": "loi", "error": err_msg}
        return

    # Normalize output filenames like GitHub Actions workflows do
    info_path = out_dir / "info.json"
    info = {}
    if info_path.is_file():
        try:
            info = json.loads(info_path.read_text(encoding="utf-8"))
        except Exception:
            info = {}

    if info.get("ok"):
        target_file = info.get("file") or "video.mp4"
        if (out_dir / "video.mp4").is_file() and not (out_dir / target_file).is_file():
            try:
                (out_dir / "video.mp4").rename(out_dir / target_file)
            except OSError:
                shutil.copy2(out_dir / "video.mp4", out_dir / target_file)
        ngang_file = info.get("file_ngang") or ""
        if ngang_file and (out_dir / "video_ngang.mp4").is_file() and not (out_dir / ngang_file).is_file():
            try:
                (out_dir / "video_ngang.mp4").rename(out_dir / ngang_file)
            except OSError:
                shutil.copy2(out_dir / "video_ngang.mp4", out_dir / ngang_file)
        info["at"] = utc_iso()
        info_path.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        # Clean heavy temp directory `_tam` / `tmp` after successful render
        for tmp_sub in ("_tam", "tmp"):
            p = out_dir / tmp_sub
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
        with JOBS_LOCK:
            JOBS[key] = {"state": "xong", "info": info, "name": target_file}
    else:
        err_msg = info.get("error")
        if not err_msg:
            tail = ""
            if log_path.is_file():
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                tail = " | ".join(lines[-3:])[:350]
            err_msg = f"Máy dựng báo lỗi (mã {rc}). {tail}".strip()
            info = {"ok": False, "error": err_msg}
            info_path.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        with JOBS_LOCK:
            JOBS[key] = {"state": "loi", "error": err_msg}


def enqueue_render(loai: str, job_id: str, job_obj: dict) -> None:
    key = f"{loai}-{job_id}"
    with JOBS_LOCK:
        JOBS[key] = {"state": "cho", "since": utc_iso(), "last_log": "Đang chờ tới lượt dựng..."}
    RENDER_POOL.submit(_run_render_task, loai, job_id, job_obj)


def get_job_status(loai: str, job_id: str) -> dict:
    key = f"{loai}-{job_id}"
    with JOBS_LOCK:
        cur = dict(JOBS[key]) if key in JOBS else None
    if cur and cur["state"] in ("cho", "dang"):
        return cur
    out_dir = RENDERS_DIR / key
    info_path = out_dir / "info.json"
    if info_path.is_file():
        try:
            info = json.loads(info_path.read_text(encoding="utf-8"))
        except Exception:
            info = {}
        mp4s = list(out_dir.glob("*.mp4"))
        if info.get("ok") and mp4s:
            return {"state": "xong", "info": info, "name": info.get("file") or mp4s[0].name}
        return {"state": "loi", "error": info.get("error") or "Máy dựng báo lỗi."}
    return cur or {"state": "loi", "error": "Không tìm thấy mã video này trên máy."}


def list_films(prefix: str, include_all: bool, extra_fn) -> dict:
    items = []
    hidden = 0
    cutoff = time.time() - GIU_NGAY * 86400
    for d in RENDERS_DIR.iterdir():
        if not d.is_dir() or not d.name.startswith(prefix):
            continue
        info_path = d / "info.json"
        if not info_path.is_file():
            continue
        try:
            info = json.loads(info_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not info.get("ok"):
            continue
        mtime = info_path.stat().st_mtime
        at_iso = info.get("at") or datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        if not include_all and mtime < cutoff:
            hidden += 1
            continue
        items.append({
            "id": d.name[len(prefix):],
            "title": info.get("title"),
            "seconds": info.get("seconds"),
            "at": at_iso,
            "script": info.get("script") or "",
            "_t": mtime,
            **extra_fn(info),
        })
    items.sort(key=lambda x: x["_t"], reverse=True)
    for it in items:
        it.pop("_t", None)
    return {"items": items, "an": hidden}


def delete_film(loai: str, job_id: str) -> None:
    jid = re.sub(r"[^a-zA-Z0-9]", "", str(job_id or ""))
    if not jid:
        return
    key = f"{loai}-{jid}"
    target = (RENDERS_DIR / key).resolve()
    if target.parent == RENDERS_DIR.resolve() and target.exists():
        shutil.rmtree(target, ignore_errors=True)
    with JOBS_LOCK:
        JOBS.pop(key, None)


def find_video_asset(loai: str, job_id: str, dl: str) -> tuple[Path | None, str]:
    out_dir = RENDERS_DIR / f"{loai}-{job_id}"
    if not out_dir.is_dir():
        return None, ""
    if dl == "bia_ngang":
        p = out_dir / "bia_ngang.jpg"
        return (p if p.is_file() else None), "image/jpeg"
    if dl == "bia":
        for p in sorted(out_dir.glob("*.jpg")):
            return p, "image/jpeg"
        return None, ""
    is_ngang = dl.startswith("ngang")
    mp4s = [p for p in sorted(out_dir.glob("*.mp4")) if p.name.endswith("_ngang_16x9.mp4") == is_ngang]
    if mp4s:
        return mp4s[0], "video/mp4"
    return None, ""


# -------------------- Background tasks --------------------
def _process_kho_bg() -> None:
    global KHO_PENDING_COUNT
    try:
        subprocess.run([sys.executable, str(ENGINE_DIR / "xu_ly_kho.py")], cwd=str(ROOT), env=child_env(), check=False)
    finally:
        with KHO_PENDING_LOCK:
            moi = ASSETS_DIR / "kho_moi"
            if moi.is_dir():
                KHO_PENDING_COUNT = sum(1 for p in moi.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
            else:
                KHO_PENDING_COUNT = 0


def _run_nghethu_bg() -> None:
    global NT_RUNNING
    try:
        subprocess.run([sys.executable, str(ENGINE_DIR / "nghe_thu.py"), str(NGHETHU_DIR)], cwd=str(ROOT), env=child_env(), check=False)
    finally:
        NT_RUNNING = False


# -------------------- HTTP Handler --------------------
class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        if os.environ.get("STUDIO_VERBOSE"):
            super().log_message(fmt, *args)

    def _send_bytes(self, body: bytes, content_type: str, status: int = 200, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", (extra or {}).get("Cache-Control", "no-store"))
        if extra:
            for k, v in extra.items():
                if k.lower() not in ("content-type", "content-length", "cache-control"):
                    self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status: int = 200, extra: dict | None = None) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(raw, "application/json; charset=utf-8", status=status, extra=extra)

    def _err(self, msg: str, status: int = 400) -> None:
        self._json({"error": msg}, status=status)

    def _read_json(self) -> dict:
        n = int(self.headers.get("Content-Length") or "0")
        if n <= 0:
            return {}
        raw = self.rfile.read(n)
        return json.loads(raw.decode("utf-8"))

    def _serve_file(self, path: Path, content_type: str | None = None, cache: str = "private, max-age=300", download_name: str = "") -> None:
        if not path or not path.is_file():
            self._send_bytes(b"Khong tim thay", "text/plain; charset=utf-8", status=404)
            return
        ct = content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        size = path.stat().st_size
        range_hdr = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if range_hdr and size > 0:
            m = re.match(r"bytes=(\d*)-(\d*)", range_hdr.strip())
            if m:
                if m.group(1):
                    start = int(m.group(1))
                if m.group(2):
                    end = min(size - 1, int(m.group(2)))
                if 0 <= start <= end < size:
                    status = 206
                else:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
        length = max(0, end - start + 1)
        self.send_response(status)
        self.send_header("Content-Type", ct)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", cache)
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{safe_name(download_name)}"')
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            f.seek(start)
            rem = length
            while rem > 0:
                chunk = f.read(min(262144, rem))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    break
                rem -= len(chunk)

    def _authed(self) -> bool:
        if not APP_PASSWORD:
            return True
        c = SimpleCookie(self.headers.get("Cookie") or "")
        tok = c["hdvt"].value if "hdvt" in c else ""
        return tok == sha256_hex(APP_PASSWORD + "|hdvetay")

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        try:
            self._handle_get()
        except Exception as e:
            traceback.print_exc()
            self._err(f"Lỗi máy chủ: {e}", 500)

    def do_POST(self) -> None:
        try:
            self._handle_post()
        except Exception as e:
            traceback.print_exc()
            self._err(f"Lỗi máy chủ: {e}", 500)

    def _handle_get(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        p = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        het = qs.get("het", [""])[0] == "1"

        # HTML pages
        pages = {
            "/": ("page.html", False),
            "/index.html": ("page.html", False),
            "/phim-hay": ("phim_hay.html", False),
            "/phim-hay/": ("phim_hay.html", False),
            "/anime": ("anime.html", False),
            "/anime/": ("anime.html", False),
            "/kich-tinh": ("kich_tinh.html", False),
            "/kich-tinh/": ("kich_tinh.html", False),
            "/ke-chuyen/mot-nguoi": ("kich_tinh.html", True),
            "/ke-chuyen/mot-nguoi/": ("kich_tinh.html", True),
            "/ke-chuyen": ("ke_chuyen.html", False),
            "/ke-chuyen/": ("ke_chuyen.html", False),
        }
        if p in pages:
            fn, dh = pages[p]
            self._send_bytes(load_html_page(fn, inject_dh=dh), "text/html; charset=utf-8")
            return

        if p in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png", "/icon-180.png", "/icon-512.png", "/favicon.ico"):
            icon_p = ASSETS_DIR / ("app_icon_512.png" if p == "/icon-512.png" else "app_icon_180.png")
            self._serve_file(icon_p, "image/png", cache="public, max-age=86400")
            return

        if p == "/manifest.webmanifest":
            manifest = {
                "name": "AI Video Studio",
                "short_name": "Video Studio",
                "start_url": "/",
                "scope": "/",
                "display": "standalone",
                "background_color": "#f7f3e9",
                "theme_color": "#2046aa",
                "lang": "vi",
                "icons": [
                    {"src": "/icon-180.png", "sizes": "180x180", "type": "image/png"},
                    {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
                ],
            }
            self._send_bytes(json.dumps(manifest).encode("utf-8"), "application/manifest+json")
            return

        if not self._authed():
            if p.startswith("/api/") or p.startswith("/img/"):
                self._err("Cần đăng nhập", 401)
                return
            self._send_bytes(b"Can dang nhap", "text/plain; charset=utf-8", 401)
            return

        # Health / info
        if p == "/api/local-info":
            self._json({
                "mode": "local",
                "data_dir": str(DATA_DIR),
                "cpu_count": os.cpu_count() or 1,
                "ffmpeg": bool(shutil.which("ffmpeg")),
            })
            return

        # TTS catalog
        if p == "/api/tts/voices":
            self._json(EL.load_catalog())
            return

        # Phim Hay
        if p == "/api/ph/catalog":
            base, lst, voices = ph_catalog()
            teller = next((i for i, nv in enumerate(lst) if nv.get("nguoi_ke")), 0)
            self._json({
                "actor": [nv["ten"] for nv in lst],
                "voices": voices,
                "piper": [g["piper"] for g in base["giong"]],
                "default_cast": [nv["giong"] for nv in lst],
                "added": [nv["ten"] for nv in lst if nv.get("tu_them")],
                "teller": teller,
                "walker": [bool(nv.get("di_bo")) for nv in lst],
                "pose": PH_POSES,
                "motion": PH_MOTIONS,
                "scene": PH_SCENES,
                "brand": "",
                "tts": EL.load_catalog(),
            })
            return

        m = re.match(r"^/ph/nv/(\d{1,3})\.png$", p)
        if m:
            _, lst, _ = ph_catalog()
            idx = int(m.group(1))
            if 0 <= idx < len(lst):
                nv = lst[idx]
                fp = (PH_USER_DIR / nv["anh"]) if nv.get("tu_them") else (PH_ENGINE / "assets" / nv["anh"])
                self._serve_file(fp, "image/png", cache="private, max-age=600")
                return
            self._err("Không có", 404)
            return

        m = re.match(r"^/ph/canh/(\d{1,2})\.jpg$", p)
        if m and int(m.group(1)) < len(PH_SCENES):
            self._serve_file(PH_ENGINE / "assets" / "canh" / f"{int(m.group(1))}.jpg", "image/jpeg", cache="private, max-age=604800")
            return

        if p == "/ph/mau.txt":
            self._serve_file(PH_ENGINE / "MAU.txt", "text/plain; charset=utf-8")
            return

        m = re.match(r"^/api/ph/trangthai/([a-zA-Z0-9]+)$", p)
        if m:
            self._json(get_job_status("ph", m.group(1)))
            return

        m = re.match(r"^/ph/v/([a-zA-Z0-9]+)(?:/(tai|ngang|ngang_tai))?$", p)
        if m:
            dl = "1" if m.group(2) == "tai" else (m.group(2) or "")
            fp, ct = find_video_asset("ph", m.group(1), dl)
            self._serve_file(fp, ct, download_name=fp.name if (fp and dl in ("1", "ngang_tai")) else "")
            return

        if p == "/api/ph/ds":
            self._json(list_films("ph-", het, lambda i: {"ngang": bool(i.get("file_ngang")), "khung": i.get("khung")}))
            return

        # Anime
        m = re.match(r"^/am/(?:([a-z0-9_]+)\.js|mau/([a-z_]+)\.txt)$", p)
        if m:
            fp = (ROOT / "anime" / f"{m.group(1)}.js") if m.group(1) else (ROOT / "anime" / "mau" / f"{m.group(2)}.txt")
            ct = "text/javascript; charset=utf-8" if m.group(1) else "text/plain; charset=utf-8"
            self._serve_file(fp, ct)
            return

        m = re.match(r"^/api/am/trangthai/([a-zA-Z0-9]+)$", p)
        if m:
            self._json(get_job_status("am", m.group(1)))
            return

        m = re.match(r"^/am/v/([a-zA-Z0-9]+)(?:/(tai|bia))?$", p)
        if m:
            dl = "1" if m.group(2) == "tai" else (m.group(2) or "")
            fp, ct = find_video_asset("am", m.group(1), dl)
            self._serve_file(fp, ct, download_name=fp.name if (fp and dl == "1") else "")
            return

        if p == "/api/am/ds":
            self._json(list_films("am-", het, lambda i: {
                "che": i.get("che"),
                "bai": i.get("bai") or "",
                "doc_chua_ro": i.get("doc_chua_ro") or [],
                "cau_mat_tieng": i.get("cau_mat_tieng") or [],
                "chua_kiem_giong": bool(i.get("chua_kiem_giong")),
            }))
            return

        # Kịch tính
        m = re.match(r"^/kt/(nhan_vat|kho|do_vat|may)\.js$", p)
        if m:
            self._serve_file(ROOT / "tong_tai" / f"{m.group(1)}.js", "text/javascript; charset=utf-8")
            return
        if p in ("/kt/mau.txt", "/kt/mau_ke.txt", "/kt/mau_du_hoc.txt"):
            nm = {
                "/kt/mau.txt": "trong_sinh_thu.txt",
                "/kt/mau_ke.txt": "hon_le_mot_nguoi_ke.txt",
                "/kt/mau_du_hoc.txt": "du_hoc_mot_nguoi_ke.txt",
            }[p]
            self._serve_file(ROOT / "tong_tai" / "phim" / nm, "text/plain; charset=utf-8")
            return
        m = re.match(r"^/kt/nen/(cu/)?([a-z0-9_]+\.jpg)$", p)
        if m:
            folder = ROOT / ("ke_chuyen" if m.group(1) else "tong_tai") / "nen"
            self._serve_file(folder / m.group(2), "image/jpeg", cache="private, max-age=604800")
            return
        m = re.match(r"^/api/kt/trangthai/([a-zA-Z0-9]+)$", p)
        if m:
            self._json(get_job_status("kt", m.group(1)))
            return
        m = re.match(r"^/kt/v/([a-zA-Z0-9]+)(?:/(tai|bia|bia_ngang|ngang|ngang_tai))?$", p)
        if m:
            dl = "1" if m.group(2) == "tai" else (m.group(2) or "")
            fp, ct = find_video_asset("kt", m.group(1), dl)
            self._serve_file(fp, ct, download_name=fp.name if (fp and dl in ("1", "ngang_tai")) else "")
            return
        if p == "/api/kt/ds":
            self._json(list_films("kt-", het, lambda i: {
                "file_ngang": i.get("file_ngang"),
                "co_doc": i.get("co_doc"),
                "bai": i.get("bai") or "",
                "doc_chua_ro": i.get("doc_chua_ro") or [],
                "cau_mat_tieng": i.get("cau_mat_tieng") or [],
                "chua_kiem_giong": bool(i.get("chua_kiem_giong")),
            }))
            return

        # Kể chuyện / Người que
        kc_map = {
            "/kc/may_dien.js": (ROOT / "ke_chuyen" / "may_dien.js", "text/javascript; charset=utf-8"),
            "/kc/mau.txt": (ROOT / "ke_chuyen" / "MAU_HU_RUOC.txt", "text/plain; charset=utf-8"),
            "/kc/mau_yt.txt": (ROOT / "ke_chuyen" / "LANG_TAP_1.txt", "text/plain; charset=utf-8"),
            "/kc/mau_chuyen.txt": (ROOT / "ke_chuyen" / "PHO_TAP_1.txt", "text/plain; charset=utf-8"),
            "/kc/mau_phim.txt": (ROOT / "ke_chuyen" / "MAU_PHIM.txt", "text/plain; charset=utf-8"),
            "/kc/mau_phim_han.txt": (ROOT / "ke_chuyen" / "MAU_PHIM_HAN.txt", "text/plain; charset=utf-8"),
            "/kc/cau_lenh_nen.txt": (ROOT / "ke_chuyen" / "CAU_LENH_NEN.txt", "text/plain; charset=utf-8"),
            "/kc/tay.ttf": (ASSETS_DIR / "PatrickHand-Regular.ttf", "font/ttf"),
            "/kc/chu.ttf": (ASSETS_DIR / "fonts" / "Montserrat.ttf", "font/ttf"),
        }
        if p in kc_map:
            self._serve_file(*kc_map[p])
            return
        if re.match(r"^/kc/than-(500|700|800)\.otf$", p):
            self._serve_file(ROOT / "ke_chuyen" / "chu" / p[4:], "font/otf", cache="private, max-age=604800")
            return
        if p == "/api/kc/nen":
            nen_dir = ROOT / "ke_chuyen" / "nen"
            co = sorted(f.stem for f in nen_dir.glob("*.jpg")) if nen_dir.is_dir() else []
            them_p = nen_dir / "_them.json"
            them = json.loads(them_p.read_text(encoding="utf-8")) if them_p.is_file() else []
            self._json({"co": co, "them": them})
            return
        m = re.match(r"^/kc/nen/([a-z0-9_]+\.jpg)$", p)
        if m:
            self._serve_file(ROOT / "ke_chuyen" / "nen" / m.group(1), "image/jpeg", cache="private, max-age=600")
            return
        m = re.match(r"^/api/kc/trangthai/([a-zA-Z0-9]+)$", p)
        if m:
            self._json(get_job_status("kc", m.group(1)))
            return
        m = re.match(r"^/kc/v/([a-zA-Z0-9]+)(?:/(tai|bia|ngang|ngang_tai))?$", p)
        if m:
            dl = "1" if m.group(2) == "tai" else (m.group(2) or "")
            fp, ct = find_video_asset("kc", m.group(1), dl)
            self._serve_file(fp, ct, download_name=fp.name if (fp and dl in ("1", "ngang_tai")) else "")
            return
        if p == "/api/kc/ds":
            self._json(list_films("kc-", het, lambda i: {
                "ngang": bool(i.get("file_ngang")),
                "khung": i.get("khung") or ("ca_hai" if i.get("file_ngang") else "doc"),
                "che": i.get("che") or "duhoc",
                "chuong": i.get("chuong") or [],
            }))
            return

        # Vẽ tay assets & data
        if p == "/api/kho":
            kho_dir = ASSETS_DIR / "kho"
            names = sorted(f.stem for f in kho_dir.glob("*.png")) if kho_dir.is_dir() else []
            kw_p = kho_dir / "_tu_khoa.json"
            meta = json.loads(kw_p.read_text(encoding="utf-8")) if kw_p.is_file() else {}
            truong_dir = ASSETS_DIR / "truong"
            truong = {}
            if truong_dir.is_dir():
                for sub in truong_dir.iterdir():
                    if sub.is_dir():
                        truong[sub.name] = sorted(f.name for f in sub.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
            self._json({
                "names": names,
                "meta": meta,
                "truong": truong,
                "ai": bool(os.environ.get("CLAUDE_KEY")),
                "link": bool(os.environ.get("SUPADATA_KEY")),
            })
            return
        if p == "/api/kho-cho":
            moi = ASSETS_DIR / "kho_moi"
            n = sum(1 for f in moi.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")) if moi.is_dir() else 0
            self._json({"n": n})
            return
        m = re.match(r"^/img/kho/([a-z0-9_]+)\.png$", p)
        if m:
            self._serve_file(ASSETS_DIR / "kho" / f"{m.group(1)}.png", "image/png", cache="private, max-age=600")
            return
        m = re.match(r"^/img/a/truong/([a-z0-9_]+)/([a-z0-9_]+\.(?:jpe?g|png|webp))$", p, re.I)
        if m:
            self._serve_file(ASSETS_DIR / "truong" / m.group(1) / m.group(2), cache="private, max-age=604800")
            return
        m = re.match(r"^/api/truong/([a-z0-9_]+)$", p)
        if m:
            tp = ROOT / "truong_data" / f"{m.group(1)}.json"
            self._json(json.loads(tp.read_text(encoding="utf-8")) if tp.is_file() else {})
            return
        if p == "/api/nhac":
            nd = ASSETS_DIR / "nhac"
            dsp = nd / "_danh_sach.json"
            meta = json.loads(dsp.read_text(encoding="utf-8")) if dsp.is_file() else {}
            lst = []
            if nd.is_dir():
                for f in sorted(nd.iterdir()):
                    if f.suffix.lower() in (".m4a", ".mp3", ".aac", ".wav", ".ogg"):
                        k = f.stem
                        m_info = meta.get(k) or {}
                        lst.append({
                            "key": k,
                            "file": f.name,
                            "ten": m_info.get("ten") or k.replace("_", " "),
                            "mo_ta": m_info.get("mo_ta") or "Nhạc tải lên",
                            "tu_soan": bool(m_info.get("tu_soan")),
                        })
            lst.sort(key=lambda x: (-(1 if x["tu_soan"] else 0), 0 if x["key"] == "nhe_nhang" else 1))
            self._json({"list": lst})
            return
        m = re.match(r"^/a/nhac/([a-z0-9_]+\.(?:m4a|mp3|aac|wav|ogg))$", p, re.I)
        if m:
            self._serve_file(ASSETS_DIR / "nhac" / m.group(1), cache="private, max-age=86400")
            return
        if p == "/api/giong":
            gdir = ASSETS_DIR / "giong"
            clones = sorted(f.name for f in gdir.iterdir() if f.suffix.lower() in (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".webm", ".mp4")) if gdir.is_dir() else []
            self._json({"voices": VIENEU_FALLBACK_VOICES, "clones": clones})
            return
        if p == "/api/nghethu":
            gj = NGHETHU_DIR / "giong.json"
            items = []
            if gj.is_file():
                try:
                    raw = json.loads(gj.read_text(encoding="utf-8"))
                    for idx, x in enumerate(raw):
                        fn = x.get("file", "")
                        if (NGHETHU_DIR / fn).is_file():
                            items.append({"label": x.get("label", fn), "id": fn})
                except Exception:
                    pass
            self._json({"items": items, "running": NT_RUNNING, "at": utc_iso() if items else None})
            return
        m = re.match(r"^/a/giong/([a-zA-Z0-9_.-]+)$", p)
        if m:
            self._serve_file(NGHETHU_DIR / m.group(1), "audio/mp4")
            return
        if p == "/api/mau-truong":
            self._serve_file(ROOT / "KICH_BAN_TRUONG_MAU.txt", "text/plain; charset=utf-8")
            return
        if p == "/api/phatam":
            pa = ENGINE_DIR / "phat_am.json"
            self._json(json.loads(pa.read_text(encoding="utf-8")) if pa.is_file() else {})
            return
        m = re.match(r"^/api/trangthai/([a-zA-Z0-9]+)$", p)
        if m:
            self._json(get_job_status("job", m.group(1)))
            return
        m = re.match(r"^/v/([a-zA-Z0-9]+)(?:/(tai|bia))?$", p)
        if m:
            dl = "1" if m.group(2) == "tai" else (m.group(2) or "")
            fp, ct = find_video_asset("job", m.group(1), dl)
            self._serve_file(fp, ct, download_name=fp.name if (fp and dl == "1") else "")
            return
        if p == "/api/ds":
            self._json(list_films("job-", het, lambda _: {}))
            return

        self._err("Không tìm thấy", 404)

    def _handle_post(self) -> None:
        p = urllib.parse.urlparse(self.path).path
        d = self._read_json()

        if p == "/api/login":
            if not APP_PASSWORD or d.get("pw") == APP_PASSWORD:
                val = sha256_hex((APP_PASSWORD or "local") + "|hdvetay")
                self._json({"ok": True}, extra={"Set-Cookie": f"hdvt={val}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax"})
                return
            self._err("Sai mật khẩu", 401)
            return

        if not self._authed():
            self._err("Cần đăng nhập", 401)
            return

        # Live ElevenLabs/CapCut TTS preview (disk-cached on D:)
        if p == "/api/tts/preview":
            voice = str(d.get("voice") or "").strip()
            lang = str(d.get("lang") or "").strip()
            rate = float(d.get("rate") or 1.0)
            vobj = EL.resolve_voice(voice, lang)
            lang_meta = next((l for l in EL.load_catalog().get("languages", []) if l["id"] == vobj["language"]), None)
            text = str(d.get("text") or "").strip()[:260] or (lang_meta["sampleText"] if lang_meta else "Hello!")
            ck = sha256_hex(f"{vobj['id']}|{rate:.2f}|{text}")[:24]
            mp3_path = TTS_CACHE_DIR / f"{ck}.mp3"
            if not mp3_path.is_file() or mp3_path.stat().st_size < 400:
                data, vobj = EL.synthesize_mp3_bytes(text, vobj["id"], rate=rate, lang=vobj["language"])
                mp3_path.write_bytes(data)
            self._serve_file(mp3_path, "audio/mpeg", cache="private, max-age=3600")
            return

        # Create render jobs (all 5 modes)
        if p == "/api/tao":
            script = str(d.get("script") or "")
            if len(script.strip()) < 20:
                return self._err("Kịch bản quá ngắn.")
            jid = make_job_id()
            job = {
                "id": jid,
                "script": script,
                "voice": str(d.get("voice") or "auto:nam")[:100],
                "lang": str(d.get("lang") or "")[:10],
                "brand": str(d.get("brand") or "")[:40],
                "phone": str(d.get("phone") or "")[:60],
                "cta": d.get("cta", True) is not False,
                "nhac": re.sub(r"[^a-z0-9_]", "", str(d.get("nhac") or "nhe_nhang"))[:50] or "tat",
                "nhac_vol": max(0, min(100, float(d.get("nhac_vol", 50)))),
                "mau": "het" if d.get("mau") == "het" else "it",
            }
            enqueue_render("job", jid, job)
            self._json({"ok": True, "id": jid})
            return

        if p == "/api/kc/tao":
            script = str(d.get("script") or "")
            if len(script.strip()) < 20:
                return self._err("Kịch bản quá ngắn.")
            jid = make_job_id()
            vm = d.get("giong_vai") or {}
            job = {
                "id": jid,
                "script": script,
                "nhac": re.sub(r"[^a-z0-9_]", "", str(d.get("nhac") or ""))[:50],
                "nhac_vol": max(0, min(100, float(d.get("nhac_vol", 50)))),
                "kenh": str(d.get("kenh") or "")[:60],
                "ghichu": str(d.get("ghichu") or "")[:80],
                "che": d.get("che") if d.get("che") in ("yt", "doi", "sankhau", "phim") else "duhoc",
                "khung": d.get("khung") if d.get("khung") in ("doc", "ngang", "ca_hai") else "ca_hai",
                "tts_voice": str(d.get("tts_voice") or "")[:100],
                "tts_lang": str(d.get("tts_lang") or "")[:10],
                "giong_vai": {str(k)[:40]: str(v)[:100] for k, v in list(vm.items())[:40]} if isinstance(vm, dict) else {},
                "bia": d.get("bia") if isinstance(d.get("bia"), dict) else None,
            }
            enqueue_render("kc", jid, job)
            self._json({"ok": True, "id": jid})
            return

        if p == "/api/am/tao":
            script = str(d.get("script") or "")
            if len(script.strip()) < 20:
                return self._err("Kịch bản quá ngắn.")
            jid = make_job_id()
            job = {
                "id": jid,
                "script": script,
                "che": d.get("che") if d.get("che") in ("ke", "duhoc", "cotich") else "ke",
                "nhac": re.sub(r"[^a-z0-9_]", "", str(d.get("nhac") or ""))[:50],
                "nhac_vol": 50,
                "giong_ke": str(d.get("giong_ke") or "")[:100],
                "tts_voice": str(d.get("tts_voice") or "")[:100],
                "tts_lang": str(d.get("tts_lang") or "")[:10],
            }
            enqueue_render("am", jid, job)
            self._json({"ok": True, "id": jid})
            return

        if p == "/api/kt/tao":
            script = str(d.get("script") or "")
            if len(script.strip()) < 20:
                return self._err("Kịch bản quá ngắn.")
            jid = make_job_id("dh" if d.get("che") == "duhoc" else "")
            job = {
                "id": jid,
                "script": script,
                "khung": d.get("khung") if d.get("khung") in ("doc", "ngang") else "ca",
                "nhac": re.sub(r"[^a-z0-9_]", "", str(d.get("nhac") or "tram_lang"))[:50],
                "nhac_vol": 50,
                "tts_voice": str(d.get("tts_voice") or "")[:100],
                "tts_lang": str(d.get("tts_lang") or "")[:10],
            }
            enqueue_render("kt", jid, job)
            self._json({"ok": True, "id": jid})
            return

        if p == "/api/ph/tao":
            script = str(d.get("script") or "")
            if len(script.strip()) < 10:
                return self._err("Kịch bản quá ngắn.")
            jid = make_job_id()
            v_req = str(d.get("voice") or "vieneu")
            if not re.match(r"^(vieneu|piper|elevenlabs:(en|ko|ja|vi|zh))$", v_req):
                v_req = "vieneu"
            giong = {str(k)[:30]: str(v)[:100] for k, v in list((d.get("giong") or {}).items())[:60]}
            job = {
                "id": jid,
                "script": script,
                "voice": v_req,
                "khung": d.get("khung") if d.get("khung") in ("doc", "ngang", "ca_hai") else "doc",
                "hd": d.get("hd", True) is not False,
                "music": d.get("music") if d.get("music") in ("tắt", "ấm áp", "căng thẳng", "bí ẩn", "buồn") else "ấm áp",
                "intro": bool(d.get("intro")),
                "subs": d.get("subs", True) is not False,
                "kenh": str(d.get("kenh") or "")[:60],
                "giong": giong,
            }
            enqueue_render("ph", jid, job)
            self._json({"ok": True, "id": jid})
            return

        # Delete jobs
        del_map = {"/api/xoa": "job", "/api/kc/xoa": "kc", "/api/am/xoa": "am", "/api/kt/xoa": "kt", "/api/ph/xoa": "ph"}
        if p in del_map:
            delete_film(del_map[p], d.get("id"))
            self._json({"ok": True})
            return

        # Phim Hay user characters
        if p == "/api/ph/them-nv":
            ten = " ".join(str(d.get("ten") or "").split()).strip()
            if not ten or len(ten) > 20:
                return self._err("Tên nhân vật 1–20 chữ.")
            base, _, voices = ph_catalog()
            if d.get("giong") not in voices:
                return self._err("Chọn giọng cho nhân vật.")
            b64 = str(d.get("anh") or "").split(",")[-1]
            raw = base64.b64decode(b64)
            if not raw.startswith(b"\x89PNG"):
                return self._err("Ảnh phải gửi dạng PNG.")
            mieng = [[round(q[0] * 418), round(q[1] * 418)] for q in d["mieng"]]
            mat = [[round(q[0] * 418), round(q[1] * 418)] for q in d["mat"]]
            gap = abs(mat[1][0] - mat[0][0])
            fname = slug_vi(ten) + ".png"
            PH_USER_DIR.mkdir(parents=True, exist_ok=True)
            (PH_USER_DIR / fname).write_bytes(raw)
            entry = {"ten": ten, "anh": fname, "giong": d["giong"], "mieng": mieng, "mat": {0: {"diem": mat, "co": [max(6, round(gap * 0.22)), max(4, round(gap * 0.14))]}}}
            lst = [nv for nv in ph_user_list() if nv.get("ten") != ten] + [entry]
            ph_save_user(lst)
            self._json({"ok": True})
            return

        if p == "/api/ph/xoa-nv":
            ten = str(d.get("ten") or "")
            lst = ph_user_list()
            keep = [nv for nv in lst if nv.get("ten") != ten]
            if len(keep) == len(lst):
                return self._err("Chỉ xóa được nhân vật tự thêm.")
            ph_save_user(keep)
            self._json({"ok": True})
            return

        # Assets upload / management
        if p == "/api/kc/nen":
            nid = str(d.get("id") or "")
            if not re.match(r"^[a-z0-9_]{2,40}$", nid):
                return self._err("Mã nơi không đúng.")
            b64 = re.sub(r"^data:image/jpeg;base64,", "", str(d.get("b64") or ""))
            raw = base64.b64decode(b64)
            nen_dir = ROOT / "ke_chuyen" / "nen"
            nen_dir.mkdir(parents=True, exist_ok=True)
            (nen_dir / f"{nid}.jpg").write_bytes(raw)
            if isinstance(d.get("moi"), dict):
                them_p = nen_dir / "_them.json"
                ds = json.loads(them_p.read_text(encoding="utf-8")) if them_p.is_file() else []
                ds = [x for x in ds if x.get("id") != nid]
                ds.append({
                    "id": nid,
                    "ten": str(d["moi"].get("ten") or "")[:40],
                    "k": str(d["moi"].get("k") or "")[:200],
                    "amb": re.sub(r"[^a-z]", "", str(d["moi"].get("amb") or "phong")),
                })
                them_p.write_text(json.dumps(ds, ensure_ascii=False, indent=1), encoding="utf-8")
            self._json({"ok": True})
            return

        if p == "/api/kho-them":
            ext = re.sub(r"[^a-z]", "", str(d.get("ext") or "png").lower())
            if ext not in ("png", "jpg", "jpeg", "webp"):
                return self._err("Chỉ nhận ảnh png, jpg, webp.")
            raw = base64.b64decode(str(d.get("b64") or ""))
            jid = make_job_id()
            moi = ASSETS_DIR / "kho_moi"
            moi.mkdir(parents=True, exist_ok=True)
            meta = {"names": d.get("names") or [], "grid": bool(d.get("grid")), "tu_khoa": d.get("tu_khoa") or []}
            (moi / f"{jid}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            (moi / f"{jid}.{ext}").write_bytes(raw)
            BG_POOL.submit(_process_kho_bg)
            self._json({"ok": True, "id": jid})
            return

        if p == "/api/kho-xoa":
            nm = re.sub(r"[^a-z0-9_]", "", str(d.get("name") or ""))
            fp = ASSETS_DIR / "kho" / f"{nm}.png"
            if fp.is_file():
                fp.unlink()
            kw_p = ASSETS_DIR / "kho" / "_tu_khoa.json"
            if kw_p.is_file():
                meta = json.loads(kw_p.read_text(encoding="utf-8"))
                meta.pop(nm, None)
                kw_p.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            self._json({"ok": True})
            return

        if p == "/api/truong-anh":
            sid = re.sub(r"[^a-z0-9_]", "_", str(d.get("school") or "").lower())[:40]
            nm = re.sub(r"[^a-z0-9_]", "_", str(d.get("name") or "").lower())[:40]
            raw = base64.b64decode(str(d.get("b64") or ""))
            dest = ASSETS_DIR / "truong" / sid
            dest.mkdir(parents=True, exist_ok=True)
            (dest / f"{nm}.jpg").write_bytes(raw)
            self._json({"ok": True, "file": f"{nm}.jpg"})
            return

        if p == "/api/nhac":
            ext = re.sub(r"[^a-z0-9]", "", str(d.get("ext") or "").lower())
            if ext not in ("m4a", "mp3", "aac", "wav", "ogg"):
                return self._err("Chỉ nhận file nhạc mp3, m4a, aac, wav, ogg.")
            ten = str(d.get("ten") or "").strip()[:50]
            key = "tl_" + slug_vi(ten)
            raw = base64.b64decode(str(d.get("b64") or ""))
            nd = ASSETS_DIR / "nhac"
            nd.mkdir(parents=True, exist_ok=True)
            (nd / f"{key}.{ext}").write_bytes(raw)
            dsp = nd / "_danh_sach.json"
            meta = json.loads(dsp.read_text(encoding="utf-8")) if dsp.is_file() else {}
            meta[key] = {"ten": ten, "mo_ta": str(d.get("nguon") or "Nhạc tải lên")[:120]}
            dsp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            self._json({"ok": True, "key": key})
            return

        if p == "/api/giong":
            safe = slug_vi(d.get("name") or "")
            ext = re.sub(r"[^a-z0-9]", "", str(d.get("ext") or "m4a").lower())
            raw = base64.b64decode(str(d.get("b64") or ""))
            gdir = ASSETS_DIR / "giong"
            gdir.mkdir(parents=True, exist_ok=True)
            (gdir / f"{safe}.{ext}").write_bytes(raw)
            self._json({"ok": True, "file": f"{safe}.{ext}"})
            return

        if p == "/api/phatam":
            pa = ENGINE_DIR / "phat_am.json"
            mp = json.loads(pa.read_text(encoding="utf-8")) if pa.is_file() else {}
            for k, v in (d.get("add") or {}).items():
                if str(k).strip() and str(v).strip():
                    mp[str(k).strip()] = str(v).strip()
            for k in d.get("remove") or []:
                mp.pop(k, None)
            pa.write_text(json.dumps(mp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self._json({"ok": True, "map": mp})
            return

        if p == "/api/nghethu":
            global NT_RUNNING
            if not NT_RUNNING:
                NT_RUNNING = True
                BG_POOL.submit(_run_nghethu_bg)
            self._json({"ok": True})
            return

        if p == "/api/viet":
            ck = os.environ.get("CLAUDE_KEY", "").strip()
            if not ck:
                return self._err("Chế độ local chưa gắn biến môi trường CLAUDE_KEY. Bạn hãy bấm 'Chép câu lệnh' để dán vào ChatGPT/Gemini/Claude.")
            payload = json.dumps({
                "model": "claude-sonnet-4-5",
                "max_tokens": 8000,
                "system": str(d.get("system") or ""),
                "messages": [{"role": "user", "content": str(d.get("user") or "")}],
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=payload,
                headers={"content-type": "application/json", "x-api-key": ck, "anthropic-version": "2023-06-01"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=90) as r:
                rd = json.loads(r.read().decode("utf-8"))
            txt = "".join(b.get("text", "") for b in rd.get("content", []) if b.get("type") == "text")
            m = re.search(r"```[a-z]*\n?([\s\S]*?)```", txt)
            self._json({"script": (m.group(1) if m else txt).strip(), "sources": []})
            return

        if p == "/api/chep-loi":
            return self._err("Chế độ local chưa gắn SUPADATA_KEY. Bạn hãy tự dán lời video vào ô bên dưới.")

        self._err("Không tìm thấy", 404)


def find_free_port(preferred: int) -> int:
    for port in (preferred, preferred + 1, preferred + 2, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    return preferred


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Video Studio Local Web App")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--open", action="store_true", help="Tự mở trình duyệt")
    parser.add_argument("--no-open", action="store_true", help="Không tự mở trình duyệt")
    args = parser.parse_args()

    # Keep stdout/stderr safe on Windows cp1252 console
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ensure_ffmpeg_on_path()
    should_open = (not args.no_open) and (args.open or bool(getattr(sys, "frozen", False)))

    # Reuse existing instance if AI Video Studio is already running on the target port
    existing_url = f"http://{args.host}:{args.port}"
    try:
        with urllib.request.urlopen(f"{existing_url}/api/local-info", timeout=1.2) as r:
            if r.status == 200:
                info = json.loads(r.read().decode("utf-8", errors="replace"))
                if isinstance(info, dict) and info.get("mode") == "local":
                    print(f"AI Video Studio dang chay san tai {existing_url}", flush=True)
                    if should_open:
                        webbrowser.open(existing_url)
                    return
    except Exception:
        pass

    port = find_free_port(args.port)
    srv = ThreadingHTTPServer((args.host, port), StudioHandler)
    url = f"http://{args.host}:{port}"
    print("=" * 60, flush=True)
    print(f"  AI Video Studio Local Web App dang chay!", flush=True)
    print(f"  Dia chi : {url}", flush=True)
    print(f"  Du lieu : {DATA_DIR}", flush=True)
    print(f"  FFmpeg  : {shutil.which('ffmpeg') or FFMPEG_EXE or 'CHUA CO'}", flush=True)
    print("  Che do  : Ve tay (/) | Ke chuyen (/ke-chuyen) | Anime (/anime)", flush=True)
    print("            Kich tinh (/kich-tinh) | Phim Hay (/phim-hay)", flush=True)
    print("=" * 60, flush=True)
    if should_open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nDa dung server.", flush=True)
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
