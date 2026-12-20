#!/usr/bin/env python3
"""mgd_claimguard: Stop-hook logic. Blocks a final answer that CLAIMS a file was created/saved/converted when the file does not exist.

  mgd_claimguard.py --text "Done, saved /home/x/Desktop/a.pdf"     -> {"block": bool, "reason": str}
  (hook mode, no --text) reads the Stop-hook JSON from stdin, takes the last assistant text from transcript_path and
  prints {"decision": "block", "reason": ...} only when it blocks; prints nothing otherwise.

Honest failure texts never block. Fail-open when the bridge is unreachable. Kill switch: ~/.mgd/claimguard.off or MGD_CLAIMGUARD_OFF=1.
Existence check: MGD_FILES_BACKEND=local (this machine) else the files bridge at MGD_FILES_URL (default http://10.0.2.100:8868).
"""
import argparse, json, os, re, sys
import urllib.request
from pathlib import Path

PATH_RE = re.compile(r"(~?/[^\s'\"`<>()\[\],;]+\.[A-Za-z0-9]{1,6})")
CLAIM_RE = re.compile(r"\b(erstellt|erzeugt|fertig|erledigt|gespeichert|abgelegt|gelegt|konvertiert|angelegt|done|saved|created|"
                      r"converted|generated|placed|written|finished|stored)\b", re.I)
FILE_RE = re.compile(r"\b(pdf|datei|file|docx?|xlsx?|pptx?|png|jpe?g|wav|mp3|mp4|csv|txt|desktop|schreibtisch|dokument|document|"
                     r"bild|image|folder|ordner)\b", re.I)
FAIL_RE = re.compile(r"(geht nicht|kann nicht|konnte nicht|nicht m[oö]glich|fehlgeschlagen|fehler|fehlt|failed|cannot|can't|"
                     r"could not|couldn't|unable|not possible|missing|did not work|nicht erstellt|not created)", re.I)


def exists(path):
    path = os.path.expanduser(path)
    if os.environ.get("MGD_FILES_BACKEND") == "local":
        return Path(path).is_file()
    url = os.environ.get("MGD_FILES_URL", "http://10.0.2.100:8868") + "/file/exists"
    req = urllib.request.Request(url, data=json.dumps({"path": path}).encode(),
                                 headers={"X-MGD": "1", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return bool(json.load(r).get("exists"))
    except Exception:
        return None  # unknown: fail open


def judge(text):
    if not text or not CLAIM_RE.search(text) or not FILE_RE.search(text) or FAIL_RE.search(text):
        return {"block": False, "reason": "no file claim"}
    paths = list(dict.fromkeys(PATH_RE.findall(text)))
    if not paths:
        return {"block": True, "reason": "You claimed a file was created or saved but named no path. Run mgd-file, "
                "and quote the path and sha256 it printed, or say plainly that it did not happen."}
    missing = [p for p in paths if exists(p) is False]
    if missing:
        return {"block": True, "reason": "You claimed a file that does not exist: %s. Create it with mgd-file and quote "
                "its ok:true result, or say plainly that it did not happen." % ", ".join(missing)}
    return {"block": False, "reason": "claimed files exist"}


def last_assistant_text(event):
    tp = event.get("transcript_path")
    if event.get("last_assistant_message"):
        return str(event["last_assistant_message"])
    try:
        lines = Path(tp).read_text().splitlines()
    except Exception:
        return ""
    for ln in reversed(lines):
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if d.get("type") == "assistant" or d.get("role") == "assistant":
            c = (d.get("message") or d).get("content")
            if isinstance(c, str):
                return c
            return "\n".join(b.get("text", "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text")
    a = ap.parse_args()
    if os.environ.get("MGD_CLAIMGUARD_OFF") == "1" or (Path.home() / ".mgd" / "claimguard.off").exists():
        if a.text is not None:
            print(json.dumps({"block": False, "reason": "guard off"}))
        return 0
    if a.text is not None:
        print(json.dumps(judge(a.text)))
        return 0
    try:
        ev = json.load(sys.stdin)
    except ValueError:
        return 0
    if ev.get("stop_hook_active"):
        return 0
    r = judge(last_assistant_text(ev))
    if r["block"]:
        print(json.dumps({"decision": "block", "reason": r["reason"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
