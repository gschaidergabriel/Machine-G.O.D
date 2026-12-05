#!/usr/bin/env python3
"""Per-stage latency of the live voice server: end of user speech -> first audible sound, over N real /turn runs.
Usage: latency_probe.py --port 8873 --log SERVER_LOG --raw q0.raw q1.raw ... [--vad-end-ms 700]
Each .raw is 16 kHz mono int16 speech (as the page sends it). The server must print "timing <stage> <s>s" lines to SERVER_LOG (run_server.py does) and
must be a separate instance (own port) so the test questions do not land in the owner's transcript. Prints a markdown table and the medians.
Stages: vad_end (fixed client wait, a constant), asr, brain (LLM + smallH), tts (whole reply, all sentences + vocoder), transfer (HTTP minus the three stages).
first_sound_now = vad_end + asr + brain + tts (the page gets the whole reply at once today); first_sound_streamed = the same with tts replaced by an estimate
for the first sentence only (tts x chars of sentence 1 / chars of reply), i.e. what sentence streaming would give. Filler time is not counted as the answer.
"""
import argparse
import json
import os
import re
import statistics
import time
import urllib.request


def run(port, log, raw, vad_end):
    body = open(raw, "rb").read()
    pos = os.path.getsize(log)
    req = urllib.request.Request("http://127.0.0.1:%d/turn" % port, data=body, headers={"X-Sample-Rate": "16000", "Content-Type": "application/octet-stream"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read())
    wall = time.time() - t0
    time.sleep(0.3)
    new = open(log, errors="replace").read()[pos:]
    st = {m.group(1): float(m.group(2)) for m in re.finditer(r"timing (\w+) ([\d.]+)s", new)}
    reply = d.get("reply", "")
    first = re.split(r"(?<=[.!?])\s+", reply.strip())[0] if reply.strip() else ""
    share = len(first) / max(1, len(reply))
    asr, brain, tts = st.get("stt", 0.0), st.get("brain", 0.0), st.get("tts", 0.0)
    return dict(heard=d.get("heard", ""), reply=reply, wall=wall, asr=asr, brain=brain, tts=tts, transfer=max(0.0, wall - asr - brain - tts),
                now=vad_end / 1000 + wall, streamed=vad_end / 1000 + asr + brain + tts * share, sentences=len(re.split(r"(?<=[.!?])\s+", reply.strip())))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8873)
    ap.add_argument("--log", required=True)
    ap.add_argument("--vad-end-ms", type=int, default=700)
    ap.add_argument("--raw", nargs="+", required=True)
    a = ap.parse_args()
    rows = [run(a.port, a.log, f, a.vad_end_ms) for f in a.raw]
    print("| # | heard | asr s | brain s | tts s | transfer s | first sound now s | first sound streamed (est.) s |\n|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(rows):
        print("| %d | %s | %.2f | %.2f | %.2f | %.2f | %.2f | %.2f |" % (i + 1, r["heard"][:40], r["asr"], r["brain"], r["tts"], r["transfer"], r["now"], r["streamed"]))
    med = lambda k: statistics.median(r[k] for r in rows)
    print("| median | | %.2f | %.2f | %.2f | %.2f | %.2f | %.2f |" % tuple(med(k) for k in ("asr", "brain", "tts", "transfer", "now", "streamed")))
    print("runs=%d vad_end=%d ms" % (len(rows), a.vad_end_ms))


if __name__ == "__main__":
    main()
