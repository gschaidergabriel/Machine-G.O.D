# Read studio key fresh via CLI each call
import subprocess
import json
import re
import shutil
import hashlib
from pathlib import Path
from subprocess import CalledProcessError

STYLES = {"interdimensional", "explainer", "noir", "trailer"}

def call(b: dict) -> dict:
    cmd = b.get("cmd")
    if cmd == "list":
        try:
            result = subprocess.run(["video", "list"], capture_output=True, text=True, check=True, timeout=20)
            jobs = []
            for ln in result.stdout.splitlines():
                p = ln.split(None, 2)
                if len(p) >= 2 and re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", p[0]):
                    jobs.append({"id": p[0], "status": p[1], "prompt": p[2] if len(p) > 2 else ""})
            return {"ok": True, "jobs": jobs}
        except CalledProcessError as e:
            return {"ok": False, "reason": e.stderr.strip() or "video list failed"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "reason": "video list timeout"}
    elif cmd == "status":
        try:
            result = subprocess.run(["video", "status"], capture_output=True, text=True, check=True, timeout=20)
            return {"ok": True, "styles": sorted(STYLES), "raw": result.stdout.strip()[:300]}
        except CalledProcessError as e:
            return {"ok": False, "reason": e.stderr.strip() or "video status failed"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "reason": "video status timeout"}
    elif cmd == "new":
        prompt = b.get("prompt", "")
        if len(prompt) > 2000:
            return {"ok": False, "reason": "prompt too long"}
        if not prompt.strip():
            return {"ok": False, "reason": "empty prompt"}
        style = b.get("style") or "noir"
        if style not in STYLES:
            return {"ok": False, "reason": "invalid style (one of %s)" % sorted(STYLES)}
        seconds = b.get("seconds") or 30
        if not isinstance(seconds, int) or seconds < 10 or seconds > 3600:
            return {"ok": False, "reason": "seconds out of range (10-3600)"}
        voice = b.get("voice")
        args = ["video", "new", prompt, "--style", style, "--seconds", str(seconds), "--json", "--timeout", str(300 + 60 * (seconds // 240))]  # long films are planned chapter by chapter
        if voice:
            args += ["--voice", voice]
        try:
            result = subprocess.run(args, capture_output=True, text=True, check=True, timeout=310 + 60 * (seconds // 240))
            data = json.loads(result.stdout)
            return {"ok": True, "id": data["id"]}
        except CalledProcessError as e:
            return {"ok": False, "reason": e.stderr.strip() or "video new failed"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "reason": "video new timeout"}
    elif cmd == "show":
        id_str = str(b.get("id") or "")
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", id_str):
            return {"ok": False, "reason": "invalid id format"}
        try:
            result = subprocess.run(["video", "show", id_str, "--json"], capture_output=True, text=True, check=True, timeout=10)
            info = json.loads(result.stdout)
        except CalledProcessError as e:
            return {"ok": False, "reason": e.stderr.strip() or "video show failed"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "reason": "video show timeout"}
        job_dir = Path.home() / "mgd-video" / "studio" / "jobs" / id_str
        mp4_path = job_dir / "out.mp4"
        status = (info.get("meta") or {}).get("status", "unknown")
        if status == "done" and mp4_path.is_file():
            out_dir = Path.home() / "mgd" / "outbox" / "youtube" / "video"
            out_dir.mkdir(parents=True, exist_ok=True)
            out_mp4 = out_dir / f"{id_str}.mp4"
            shutil.copy2(mp4_path, out_mp4)
            size = out_mp4.stat().st_size
            h = hashlib.sha256()
            with open(out_mp4, "rb") as f:
                for chunk in iter(lambda: f.read(4096), b""):
                    h.update(chunk)
            sha256 = h.hexdigest()
            try:
                ffprobe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_mp4)], capture_output=True, text=True, check=True, timeout=10)
                duration = ffprobe.stdout.strip()
            except CalledProcessError as e:
                return {"ok": False, "reason": e.stderr.strip() or "ffprobe failed"}
            except subprocess.TimeoutExpired:
                return {"ok": False, "reason": "ffprobe timeout"}
            return {"ok": True, "status": "done", "path": str(out_mp4), "bytes": size, "sha256": sha256, "duration": duration}
        else:
            beats = ((info.get("plan") or {}).get("beats")) or []
            return {"ok": True, "status": status, "beats": [{"kind": x.get("kind"), "text": str(x.get("text") or x.get("heading") or "")[:160]} for x in beats][:30],
                    "error": (info.get("meta") or {}).get("error")}
    elif cmd == "approve":
        id_str = str(b.get("id") or "")
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{4}", id_str):
            return {"ok": False, "reason": "invalid id format"}
        try:
            info = json.loads(subprocess.run(["video", "show", id_str], capture_output=True, text=True, check=True, timeout=20).stdout)
        except (CalledProcessError, subprocess.TimeoutExpired, ValueError) as e:
            return {"ok": False, "reason": "job not found or unreadable: %s" % str(e)[:120]}
        if (info.get("meta") or {}).get("status") != "planned":
            return {"ok": False, "reason": "job is %s, only a planned job can be approved" % (info.get("meta") or {}).get("status")}
        subprocess.Popen(["video", "approve", id_str, "--json", "--timeout", "1500"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"ok": True, "started": id_str, "note": "building takes minutes; poll show until status is done"}
    elif cmd == "url":
        try:
            u = subprocess.run(["video", "url"], capture_output=True, text=True, check=True, timeout=20).stdout.strip()
            return {"ok": True, "url": u} if u.startswith("http://127.0.0.1:") else {"ok": False, "reason": "studio returned no local url"}
        except (CalledProcessError, subprocess.TimeoutExpired) as e:
            return {"ok": False, "reason": "video url failed: %s" % str(e)[:120]}
    else:
        return {"ok": False, "reason": "unknown command"}