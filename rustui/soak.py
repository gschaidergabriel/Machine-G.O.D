#!/usr/bin/env python3
"""Soak driver for the Rust UI: server + headless Chrome for N minutes, samples every 30 s (RSS, fds, panics, JS heap, DOM nodes), verdict at the end.
  rustui/soak.sh --minutes 30 --fake    fake VM GUI: chats every 2 min, VM down for 20 s every 5 min (reconnect soak)
  rustui/soak.sh --minutes 30 --live    real VM GUI (read-only polls only, no chat is sent)
Prints SOAK-RESULT: PASS|FAIL and writes a CSV. Does not touch port 8867."""
import argparse, json, os, subprocess, sys, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ui_rust_check as U   # fake GUI + helpers

ap = argparse.ArgumentParser()
ap.add_argument("--minutes", type=float, default=30)
ap.add_argument("--fake", action="store_true")
ap.add_argument("--live", action="store_true")
ap.add_argument("--out", default="/var/tmp/mgd-rustui-soak")
a = ap.parse_args()
if not (a.fake or a.live):
    a.fake = True
mode = "fake" if a.fake else "live"
fake = ctl = None
if a.fake:
    fake = U.Fake(U.free_port())
    ctl = U.Ctl(fake)
    gui = fake.port
else:
    gui = 8861
srv, port = U.start_server(gui)
assert U.wait_up(port), "server did not start"
cmd = ["node", os.path.join(ROOT, "rustui", "soak_browser.mjs"), "http://127.0.0.1:%d" % port, str(a.minutes)] + (["http://127.0.0.1:%d" % ctl.port] if ctl else [])
br = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
pages = []
threading.Thread(target=lambda: [pages.append(json.loads(l)) for l in br.stdout if l.startswith("{")], daemon=True).start()


def proc_stat(pid):
    rss = int(open("/proc/%d/statm" % pid).read().split()[1]) * 4
    fds = len(os.listdir("/proc/%d/fd" % pid))
    thr = len(os.listdir("/proc/%d/task" % pid))
    return rss, fds, thr


rows = []
t0 = time.time()
csv = a.out + "-%s.csv" % mode
with open(csv, "w") as f:
    f.write("t_s,server_rss_kb,server_fds,server_threads,panics,handler_panics,requests,errors_5xx,upstream_fail,conns,tunnels\n")
    while time.time() - t0 < a.minutes * 60 + 5 and br.poll() is None:
        try:
            st = json.loads(U.get(port, "/rustui/status", timeout=5)[1])
            rss, fds, thr = proc_stat(srv.pid)
            row = [round(time.time() - t0), rss, fds, thr, st["panics"], st["handler_panics"], st["requests"], st["errors_5xx"], st["upstream_fail"], st["connections"], st["tunnels"]]
        except Exception as e:     # a dead server is a soak failure, keep sampling the rest
            row = [round(time.time() - t0)] + [-1] * 10
            print("server sample failed:", e)
        rows.append(row)
        f.write(",".join(map(str, row)) + "\n")
        f.flush()
        time.sleep(30 - ((time.time() - t0) % 30))
try:
    br.wait(60)
except subprocess.TimeoutExpired:
    br.kill()
alive = srv.poll() is None
srv.terminate()
if fake:
    fake.down()
bad = []
ok = [r for r in rows if r[1] > 0]
if not alive:
    bad.append("server process died during the soak (rc=%s)" % srv.returncode)
if len(ok) < 4 or len(pages) < 4:
    bad.append("too few samples (server %d, page %d)" % (len(ok), len(pages)))
else:
    w = max(2, len(ok) // 4)   # warm-up: the first quarter fills the bounded windows (stream 200 thoughts, transcript 80 messages); compare the mean of the next 3 vs the last 3
    s = ok[w:]
    m = lambda xs: sum(xs) / len(xs)
    d_rss = m([r[1] for r in s[-3:]]) - m([r[1] for r in s[:3]])
    d_fd = s[-1][2] - s[0][2]
    if max(r[4] for r in ok) != 0 or max(r[5] for r in ok) != 0:
        bad.append("panics seen: %s" % max(r[4] for r in ok))
    if d_rss > 3000:
        bad.append("server RSS grew %.0f kB" % d_rss)
    if d_fd > 5:
        bad.append("server fds grew by %d" % d_fd)
    p = pages[w:]
    d_ren = m([x["renderer_mb"] for x in p[-3:]]) - m([x["renderer_mb"] for x in p[:3]])
    d_heap = m([x["js_heap_mb"] or 0 for x in p[-3:]]) - m([x["js_heap_mb"] or 0 for x in p[:3]])
    other = lambda x: x["page"]["nodes"] - x["page"]["chat_nodes"] - x["page"].get("slog_nodes", 0)   # everything except the two windowed lists (transcript, stream)
    d_nodes = other(p[-1]) - other(p[0])
    if d_ren > 60:
        bad.append("renderer RSS grew %.1f MB" % d_ren)
    if d_heap > 20:
        bad.append("JS heap grew %.1f MB" % d_heap)
    if d_nodes > 400:
        bad.append("DOM nodes outside the transcript grew by %d" % d_nodes)
    if max(x["page"].get("bub", 0) for x in pages if x["page"]) > 200:
        bad.append("stream window unbounded: %d thoughts in the DOM" % max(x["page"]["bub"] for x in pages if x["page"]))
    if max(x["page"]["chat_nodes"] for x in pages if x["page"]) > 150000:
        bad.append("transcript DOM unbounded: %d nodes" % max(x["page"]["chat_nodes"] for x in pages if x["page"]))
    if any((x["page"] or {}).get("restarts", 0) for x in pages):
        bad.append("the page restarted itself during the soak")
    if pages[-1]["errors"]:
        bad.append("page exceptions: %d" % pages[-1]["errors"])
    if a.fake:
        c, o = pages[-1]["chats"], pages[-1]["outs"]
        if c["started"] != c["done"]:
            bad.append("chats started %d done %d" % (c["started"], c["done"]))
        if o["induced"] != o["recovered"]:
            bad.append("VM outages induced %d recovered %d" % (o["induced"], o["recovered"]))
    print("SOAK mode=%s minutes=%.0f samples=%d/%d" % (mode, a.minutes, len(ok), len(pages)))
    print("SOAK server_rss_kb first=%d last=%d delta=%+.0f fds first=%d last=%d threads=%d requests=%d 5xx=%d upstream_fail=%d panics=%d" % (s[0][1], s[-1][1], d_rss, s[0][2], s[-1][2], s[-1][3], ok[-1][6], ok[-1][7], ok[-1][8], ok[-1][4]))
    print("SOAK renderer_mb first=%.1f last=%.1f delta=%+.1f js_heap_delta_mb=%+.1f dom_nodes_outside_transcript delta=%+d stream_bubbles last=%d transcript_nodes last=%d (windowed to the newest 80 messages) listeners last=%s" % (p[0]["renderer_mb"], p[-1]["renderer_mb"], d_ren, d_heap, d_nodes, p[-1]["page"].get("bub", 0), p[-1]["page"]["chat_nodes"], p[-1]["listeners"]))
    if a.fake:
        print("SOAK chats=%s outages=%s" % (pages[-1]["chats"], pages[-1]["outs"]))
json.dump(pages, open(a.out + "-%s-page.json" % mode, "w"))
print("SOAK csv %s" % csv)
print("SOAK-RESULT: %s%s" % ("PASS" if not bad else "FAIL", "" if not bad else " " + "; ".join(bad)))
sys.exit(1 if bad else 0)
