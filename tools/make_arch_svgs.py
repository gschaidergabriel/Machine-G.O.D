#!/usr/bin/env python3
"""Regenerate docs/img/arch-*.svg (the architecture graphics of the README). Pure stdlib, no fonts or URLs fetched.

Every fact in these pictures comes from the code: ports from bin/mgd, units from guest/MANIFEST, flows from
sync/ + guest/opt/mgd (mgd_browser.py, mgd_image.py, mgd_imagehost.py, mgd_cookies.py). Palette: black, grey, white, blood red.
Usage: python3 tools/make_arch_svgs.py [outdir]    (default docs/img)
"""
import html
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "docs", "img"))
BG, PANEL, BOX, LINE, TXT, DIM, RED, HOT = "#0b0b0d", "#121215", "#1a1a1e", "#2c2c33", "#ececf0", "#9a9aa6", "#c81e28", "#ff2d37"
SANS, MONO = "DejaVu Sans, Verdana, Arial, sans-serif", "DejaVu Sans Mono, Menlo, Consolas, monospace"


class Svg:
    def __init__(self, w, h, title, sub):
        self.w, self.h, self.p = w, h, []
        self.p.append('<rect width="%d" height="%d" fill="%s"/>' % (w, h, BG))
        self.p.append('<rect width="%d" height="4" fill="%s"/>' % (w, RED))
        self.text(40, 52, title, 26, TXT, "700", spacing=2)
        self.text(40, 76, sub, 14, DIM)
        self.text(w - 40, h - 18, "Machine G.O.D. · EntityOS VM · architecture", 11, DIM, anchor="end")

    def text(self, x, y, t, size=13, fill=TXT, weight="400", anchor="start", mono=False, spacing=0):
        self.p.append('<text x="%s" y="%s" font-family="%s" font-size="%s" fill="%s" font-weight="%s" text-anchor="%s"%s>%s</text>' % (
            x, y, MONO if mono else SANS, size, fill, weight, anchor, ' letter-spacing="%s"' % spacing if spacing else "", html.escape(t)))

    def rect(self, x, y, w, h, fill=BOX, stroke=LINE, rx=8, sw=1, dash=None):
        self.p.append('<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="%s" stroke="%s" stroke-width="%s"%s/>' % (
            x, y, w, h, rx, fill, stroke, sw, ' stroke-dasharray="%s"' % dash if dash else ""))

    def panel(self, x, y, w, h, label, hot=False):
        self.rect(x, y, w, h, PANEL, RED if hot else LINE, 10, 1.5 if hot else 1)
        self.text(x + 16, y + 24, label, 12, HOT if hot else DIM, "700", spacing=1.5)

    def box(self, x, y, w, h, title, lines=(), hot=False, port=None):
        self.rect(x, y, w, h, BOX, HOT if hot else LINE, 7, 1.6 if hot else 1)
        self.p.append('<rect x="%s" y="%s" width="4" height="%s" rx="2" fill="%s"/>' % (x, y + 8, h - 16, RED if hot else "#55555e"))
        self.text(x + 16, y + 24, title, 13.5, TXT, "700")
        for i, ln in enumerate(lines):
            self.text(x + 16, y + 43 + i * 16, ln, 11.5, DIM)
        if port:
            self.text(x + w - 12, y + 24, port, 12, HOT, "700", anchor="end", mono=True)

    def arrow(self, x1, y1, x2, y2, label=None, hot=False, dash=False, both=False):
        c = HOT if hot else "#7a7a86"
        self.p.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="1.8"%s marker-end="url(#%s)"%s/>' % (
            x1, y1, x2, y2, c, ' stroke-dasharray="6 4"' if dash else "", "ah" if hot else "ad",
            ' marker-start="url(#%s)"' % ("ah" if hot else "ad") if both else ""))
        if label:
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            wd = 7.2 * len(label) + 14
            self.rect(mx - wd / 2, my - 22 if y1 == y2 else my - 9, wd, 18, BG, "none", 4)
            self.text(mx, (my - 9) if y1 == y2 else (my + 4), label, 11, HOT if hot else DIM, "700", anchor="middle", mono=True)

    def save(self, name):
        defs = ('<defs><marker id="ad" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#7a7a86"/></marker>'
                '<marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="%s"/></marker></defs>' % HOT)
        s = '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">%s%s</svg>\n' % (self.w, self.h, self.w, self.h, defs, "".join(self.p))
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, name), "w") as f:
            f.write(s)
        print(name, len(s))


def system():
    s = Svg(1280, 750, "1 · THE SYSTEM", "One laptop, one sealed VM. Everything the VM may reach is a named, audited port on the host.")
    s.panel(40, 100, 520, 590, "HOST · the laptop (KVM, no sudo)")
    s.panel(720, 100, 520, 590, "VM · EntityOS guest (Debian 13, python3, no DNS)", hot=True)
    s.rect(596, 100, 88, 590, "#150b0d", RED, 6, 1.2, "7 5")
    s.text(640, 640, "QEMU", 13, HOT, "700", anchor="middle", spacing=2)
    s.text(640, 658, "user-net", 11, DIM, anchor="middle")
    s.text(640, 674, "restrict=on", 11, DIM, anchor="middle", mono=True)
    rows = [
        ("API-OMNI-BRAIN (omnipool)", ["free-model pool, /v1/messages", "the app key never leaves the host"], "8799",
         "Harness", ["machine-god-core + agent CLI", "hooks, skills, plugins ported from the host"]),
        ("Browser bridge", ["Machine God's own Chrome, ChatGPT studio", "cookie transfer behind a human Yes"], "8865",
         "Console GUI · mgd-gui", ["Studio, Logins, Browser, EntityTube", "you open it at 127.0.0.1:8861 → guest :8851"]),
        ("Mail bridge", ["host-side mail access, audited"], "8866", "Mail", ["asks the bridge, holds no credentials"]),
        ("arXiv gate", ["reaches export.arxiv.org only"], "8867", "Interest organ (GRF)", ["reads science through the gate, nothing else"]),
        ("Files bridge", ["create and convert real files", "viewer backend"], "8868", "File cards + viewer", ["a card only for files that really exist"]),
    ]
    y = 140
    for ht, hl, port, vt, vl in rows:
        s.box(60, y, 480, 62, ht, hl, port=port)
        s.box(740, y, 480, 62, vt, vl)
        s.arrow(738, y + 31, 542, y + 31, port, hot=(port == "8799"), both=False)
        y += 80
    s.box(60, 540, 480, 62, "bin/mgd launcher", ["QEMU/KVM, rootless image build, sync, deploy"])
    s.box(740, 540, 480, 62, "Cognition + memory", ["GWT · bio layer · GRF · immune · brain DB", "persistent /home/mg on a second virtio disk (data.img)"], hot=True)
    s.box(60, 612, 480, 62, "~/mgd state on the host", ["data.img, audit log, Chrome profile, rollbacks"])
    s.arrow(542, 571, 738, 571, "virtio-blk", dash=True)
    s.text(40, 718, "The guest never downloads anything. No DNS, no internet, no keys: exactly five forwarded ports.", 12.5, TXT, "700")
    s.save("arch-1-system.svg")


def layers():
    s = Svg(1280, 820, "2 · INSIDE THE VM", "Four layers on one machine. Units are systemd services; the GUI is the only door for you.")
    L = [
        ("INTERFACE · mgd-gui :8851", False, [("Console", "xterm + WebSocket pty"), ("Media drawer", "images, video, files"), ("Studio", "mask brush + side chat"),
                                                  ("Logins", "cookie move, human Yes"), ("EntityTube", ":8872, VLC playback"), ("File cards", "viewer for real files")]),
        ("HARNESS", False, [("machine-god-core", "Rust TUI"), ("Agent CLI", "claude, headless"), ("Hooks + skills", "ported from the host"),
                            ("Plugins + MCP", "as configured on host"), ("Omnipool client", "10.0.2.100:8799")]),
        ("COGNITION", True, [("Global workspace", "competition, broadcast"), ("Signal router", "lanes and classes"), ("Immune layer", "mgd-immune"),
                             ("Bio layer", "neuromodulation over GWT"), ("GRF self-model", "9 parts, mgd-grf"), ("EEA", "endogenous activation")]),
        ("MEMORY AND BODY", False, [("Brain DB", "mgd-brain, FTS5 ledger"), ("DB gateway", "mgd-dbgw, token auth"), ("Pulse", "mgd-pulse"),
                                    ("Digital twin", "mgd-zwilling"), ("Status", "mgd-status"), ("/home/mg", "data.img, persistent")]),
    ]
    y = 100
    for i, (label, hot, items) in enumerate(L):
        s.panel(40, y, 1200, 140, label, hot)
        n = len(items)
        w = (1200 - 48 - (n - 1) * 14) / n
        for j, (t, d) in enumerate(items):
            s.box(64 + j * (w + 14), y + 40, w, 80, t, [d], hot=hot)
        if i < 3:
            s.arrow(640, y + 142, 640, y + 178, ["user input / answers", "calls and context", "state reads and writes"][i], both=True, hot=(i == 1))
        y += 180
    s.save("arch-2-inside-the-vm.svg")


def trust():
    s = Svg(1280, 700, "3 · WHO MAY DO WHAT", "Two real flows. The VM asks, the host decides, and a human gates the one thing that matters.")

    def flow(y, label, cols, hot_idx):
        s.panel(40, y, 1200, 205, label)
        w = 204
        for j, (t, ls, lane) in enumerate(cols):
            x = 64 + j * (w + 33)
            s.text(x + 2, y + 50, lane, 10.5, HOT if j == hot_idx else DIM, "700", spacing=1)
            s.box(x, y + 60, w, 118, t, ls, hot=(j == hot_idx))
            if j:
                s.arrow(x - 31, y + 119, x - 2, y + 119, hot=(j == hot_idx or j - 1 == hot_idx))
    flow(100, "A · IMAGE JOB  (one ChatGPT message at a time)", [
        ("Studio", ["mask + side chat", "POST /api/image/edit", "timer, chat locked"], "VM"),
        ("Bridge :8865", ["X-MGD: 1, no Origin", "one job at a time", "audit line per job"], "HOST BRIDGE"),
        ("bild CLI", ["uploads the image", "sends regions + text", "no retries"], "HOST TOOL"),
        ("ChatGPT studio", ["edits in the background", "your account, your quota"], "EXTERNAL"),
        ("Media drawer", ["result stored once", "version history", "compare with original"], "VM")], -1)
    flow(325, "B · MOVE MY LOGINS  (cookies of the ticked sites, never values)", [
        ("Logins panel", ["pick profile, tick sites", "POST /api/logins/transfer"], "VM"),
        ("Bridge :8865", ["X-MGD: 1, no Origin", "one transfer at a time", "audits names + counts"], "HOST BRIDGE"),
        ("YOU CLICK YES", ["native desktop dialog", "no display, no answer,", "or No = 403, nothing copied"], "HUMAN GATE"),
        ("SQL row copy", ["encrypted rows only", "ticked domains only", "values never read"], "HOST"),
        ("Backup + merge", ["Cookies.bak-<time>", "Chrome restarts", "self-setup report"], "HOST")], 2)
    s.rect(40, 545, 1200, 110, PANEL, RED, 10, 1.5)
    s.text(60, 575, "THE GUEST NEVER HAS", 12, HOT, "700", spacing=1.5)
    for k, t in enumerate(["API keys", "DNS / internet", "the secret vault", "your passwords", "cookie values"]):
        s.box(60 + k * 233, 589, 213, 46, t, [])
    s.save("arch-3-trust-and-gates.svg")


def repo():
    s = Svg(1280, 800, "4 · THE REPOSITORY", "main is the curated current state of the VM. Work lands on branches first.")
    s.panel(40, 100, 400, 650, "LAYOUT")
    tree = [("bin/mgd", "host launcher: build, sync, up, down, open"), ("image/", "rootless image build + patching, ROLLBACK per deploy"),
            ("guest/", "everything inside the VM: opt/mgd, units, MANIFEST"), ("sync/", "host bridges and gates, user units"),
            ("tools/", "deploy-gui.sh, screenshot + graphic generators"), ("docs/", "specs, status notes, bench results"), ("tests/", "host-side tests, UI check")]
    for i, (p, d) in enumerate(tree):
        s.box(60, 140 + i * 84, 360, 70, p, [d])
    s.panel(480, 100, 760, 650, "BRANCHES")
    s.rect(510, 166, 700, 6, RED, "none", 3)
    s.text(510, 156, "main · current VM state", 14, HOT, "700")
    groups = [
        ("MERGED INTO MAIN", ["feat/image-studio", "feat/mgd-files"], False),
        ("FEATURES IN FLIGHT", ["feat/console-media", "feat/entitytube", "feat/ui-wow", "feat/frank-name", "feat/frank-name-peers", "feat/grf-broadcast", "feat/immune-entity", "feat/mgd-android"], True),
        ("FIXES + INTEGRATION", ["fix/mgd-bugs-20261215", "integrate/immune-bugfix-20261215"], False),
        ("RESEARCH + DOCS", ["bio/gwt-biology", "docs/readme", "docs/readme-architecture"], False),
    ]
    y = 196
    for label, names, hot in groups:
        s.text(510, y + 14, label, 11, HOT if hot else DIM, "700", spacing=1.5)
        y += 26
        for k, nm in enumerate(names):
            col, row = k % 2, k // 2
            x, yy = 510 + col * 352, y + row * 40
            s.rect(x, yy, 336, 32, BOX, HOT if hot else LINE, 16, 1.4 if hot else 1)
            s.text(x + 18, yy + 21, nm, 12, TXT, mono=True)
        y += ((len(names) + 1) // 2) * 40 + 14
    s.rect(510, 690, 700, 44, "#150b0d", RED, 8, 1.2)
    s.text(528, 717, "Rule: work on a branch, scan the diff for secrets and keys, push the branch. main is curated.", 12.5, TXT, "700")
    s.save("arch-4-repository.svg")


if __name__ == "__main__":
    system()
    layers()
    trust()
    repo()
