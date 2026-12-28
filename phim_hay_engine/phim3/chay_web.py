"""Dựng phim cho bản web (chạy trên GitHub Actions).

python chay_web.py job.json out

job.json: {"script", "voice": "vieneu"|"piper", "khung": "doc"|"ngang"|"ca_hai",
           "hd", "music", "intro", "subs", "kenh", "giong": {"Tên vai": "Tên giọng"}}
Kết quả trong thư mục out: video.mp4 (dọc), video_ngang.mp4 (ngang), info.json.
"""

import json, os, shutil, sys, traceback
from pathlib import Path

import cv2


def seconds(path):
    cap = cv2.VideoCapture(str(path))
    n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS) or 24
    cap.release()
    return round(n / fps, 1)


def main(job_path, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    info = {"ok": False, "loai": "phim_hay", "script": job.get("script", "")[:45000]}
    try:
        import kho, studio
        from story import parse

        title, _, warn = parse(job["script"])
        names = [g["vieneu"] for g in kho.giong]
        chosen = job.get("giong") or {}
        cast = []
        for nv in kho.nhan_vat:
            v = chosen.get(nv["ten"])
            cast.append(names.index(v) if v in names else nv["giong"])
        khung = job.get("khung", "doc")
        ratios = {"doc": ["9:16"], "ngang": ["16:9"], "ca_hai": ["9:16", "16:9"]}.get(khung, ["9:16"])
        voice = str(job.get("voice") or "vieneu")
        if voice not in ("vieneu", "piper") and not voice.startswith("elevenlabs:"):
            voice = "vieneu"
        cloud_cast = [""] * len(kho.nhan_vat)
        if voice.startswith("elevenlabs:"):
            lang_code = voice.split(":", 1)[1]
            eng_dir = Path(__file__).resolve().parents[2] / "engine"
            if str(eng_dir) not in sys.path:
                sys.path.insert(0, str(eng_dir))
            import elevenlabs_tts as EL
            sp_list = [(nv["ten"], bool(nv.get("nguoi_ke"))) for nv in kho.nhan_vat]
            assigned = EL.assign_cast_voices(sp_list, f"auto_11labs:{lang_code}", lang_code)
            for idx, nv in enumerate(kho.nhan_vat):
                pick_v = str(chosen.get(nv["ten"]) or "")
                if pick_v.startswith(("elevenlabs:", "capcut:")):
                    cloud_cast[idx] = pick_v
                else:
                    cloud_cast[idx] = assigned.get(nv["ten"], EL.get_default_voice(lang_code))["id"]
        if os.environ.get("FAKE_TTS"):  # kiểm thử không cần mô hình giọng
            voice = "thu"
        music = job.get("music") if job.get("music") in ("tắt", "ấm áp", "căng thẳng", "bí ẩn", "buồn") else "ấm áp"
        brand = " ".join(str(job.get("kenh") or "").split())[:60].replace(" / ", "   /   ")
        name = kho.slug(title or "phim_hay") or "phim_hay"
        files = {}
        for ratio in ratios:
            opts = dict(
                script=job["script"], voice=voice, ratio=ratio, hd=bool(job.get("hd", True)),
                music=music, intro=bool(job.get("intro")), subs=bool(job.get("subs", True)),
                kenh=brand, cast=cast, cloud_cast=cloud_cast,
            )

            def report(i, n, msg):
                print(f"[{ratio}] {msg}", flush=True)

            video = studio.build(opts, report)
            if ratio == "9:16":
                shutil.copyfile(video, out / "video.mp4")
                files["file"] = name + ".mp4"
            else:
                shutil.copyfile(video, out / ("video.mp4" if len(ratios) == 1 else "video_ngang.mp4"))
                if len(ratios) == 1:
                    files["file"] = name + "_16x9.mp4"
                else:
                    files["file_ngang"] = name + "_ngang_16x9.mp4"
        info.update(
            ok=True, title=title or "Phim Hay", khung=khung, voice=voice,
            seconds=seconds(out / "video.mp4"), canh_bao=warn[:5], **files,
        )
    except Exception as e:
        traceback.print_exc()
        info["error"] = (str(e) or type(e).__name__)[:400]
    (out / "info.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return 0 if info["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
