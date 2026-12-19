#!/usr/bin/env python3
"""tg_probe: Telegram-Pfad von Machine God OHNE echtes Telegram testen. Baut dieselbe Bridge wie mgd_telegram.main() (Prompt, Daten-Block, schneller Pfad, Host-Zugang, Folgenachrichten-Kontext),
aber mit einem Fake-Telegram: nichts geht an Andreas' Chat, Antworten werden gedruckt. Der Verlauf liegt in einem Wegwerf-Ordner; nur der Host-Zugang (hostzugang/) zeigt auf den echten.
Aufruf: tg_probe.py [--timeout S] "Nachricht 1" ["Nachricht 2" ...]   (die Nachrichten laufen nacheinander wie im echten Chat)
Nicht gleichzeitig mit einem echten Telegram-Auftrag starten (der Host-Zugang ist ein gemeinsamer Lease)."""
import json, os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "guest/opt/mgd"))
import mgd_telegram as T
import mgd_tg_kontext as KX

class FakeTG:
    def __init__(self): self.out, self.batch = [], []
    def __call__(self, method, params):
        if method == "getUpdates":
            b, self.batch = self.batch, []
            return b
        if method == "sendMessage": self.out.append(params["text"])
        return {"ok": True}

UID0 = int(time.time()) % 10**7 * 100

def main(argv):
    timeout, msgs = 900, []
    it = iter(argv)
    for a in it:
        if a == "--timeout": timeout = int(next(it))
        else: msgs.append(a)
    home = Path(tempfile.mkdtemp(prefix="tgprobe-"))
    (home / "telegram").mkdir()
    (home / "telegram" / "owner.json").write_text(json.dumps({"chat_id": 7}))
    real = Path(os.path.expanduser("~/mgd"))
    if (real / "hostzugang").exists(): (home / "hostzugang").symlink_to(real / "hostzugang")
    (home / "telegram" / "conv.json").write_text(json.dumps({"gen": 1000 + int(time.time()) % 100000, "n": 1, "last": time.time()}))   # eigene Sitzung, nicht die echte tg-conv
    tg = FakeTG()
    b = T.Bridge(home, tg, timeout=timeout, tg_ids=None, tts=None, voice=None, fast=T.fast_chat, kontext=KX.default_kontext())
    for i, m in enumerate(msgs, 1):
        tg.out.clear()
        tg.batch = [{"update_id": UID0 + i, "message": {"message_id": UID0 + i, "date": int(time.time()), "text": m, "chat": {"id": 7, "type": "private"}}}]
        t0 = time.monotonic()
        b.step()
        dt = time.monotonic() - t0
        print("=== [%d] Frage: %s\n=== Dauer %.0f s, %d Nachricht(en)" % (i, m, dt, len(tg.out)))
        for o in tg.out: print(o)
    print("PROBE_DONE", home)
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
