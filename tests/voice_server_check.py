#!/usr/bin/env python3
"""U12 acceptance: standalone live-voice server (stdlib http.server) with injected stt/brain/tts, no model loads, no network beyond 127.0.0.1.
Unit under test: guest/opt/mgd/voice/server.py (stdlib only at import time). Contract:
  make_server(port, stt, brain, tts, flag_path, on_text=None, page_path=None) -> ThreadingHTTPServer bound to 127.0.0.1:port (port 0 = free port),
      serve with .serve_forever() in a thread; .server_address[1] is the port
    stt(pcm16_bytes, sr) -> str            brain(text, speaker) -> {"reply": str, "status": str}            tts(text) -> (wav_bytes, [viseme_dict, ...])
    on_text(role, text) is called for every heard ("user") and spoken ("assistant") sentence BEFORE the audio is returned
  GET  /            -> 200 text/html, the page (page_path or a built-in one) with a button element id="mic" and the words "Machine God"
  GET  /state       -> 200 json {"blocked": bool, "ready": true, "turns": int}
  POST /turn        raw body = 16 kHz mono int16 PCM, header X-Sample-Rate optional -> 200 json {"heard","reply","status","audio_b64","visemes"}
                    empty or silent audio (stt returns "") -> 200 {"heard": "", "reply": "", ...} and the brain is NOT called
  POST /text        json {"text": "..."} -> same json as /turn without stt (typed fallback)
  POST /block       json {"blocked": true|false} -> 200 {"blocked": bool}; only accepted when the Host is 127.0.0.1/localhost and the header X-Actor is "owner_gui"
                    (else 403); writes/removes flag_path via the same rule as core.set_block
  While flag_path exists: /turn and /text answer 403 {"error": "voice_blocked"} and stt/brain/tts are NEVER called; /state still works and says blocked
  POST /confirm json {"id","approve"} (only when make_server got on_confirm): needs Host 127.0.0.1/localhost and header X-Actor owner_gui (else 403), 403 voice_blocked while blocked, answers like /turn with the handler's reply; /turn and /text pass a brain result's "action" dict through to the page
  GET /filler?n=K -> 200 audio/wav of fillers[K % len] when make_server got a non-empty fillers list, else 404
  Any other route -> 404. Body larger than 20 MB -> 413. Exceptions in stt/brain/tts -> 502 json {"error": ...} and the server keeps running.
Marker: VOICE-SERVER-PASS (also prints VOICE-BLOCK-PASS when the block cases hold)
"""
import base64
import json
import os
import sys
import threading
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir, FAILS  # noqa: E402

sv = load("guest/opt/mgd/voice/server.py", "vserver")
calls = {"stt": 0, "brain": 0, "tts": 0}
texts = []
d = tmpdir()
flag = os.path.join(d, "voice_blocked")


def stt(pcm, sr):
    calls["stt"] += 1
    if sr != 16000 or len(pcm) < 3200:
        return ""
    return "hallo wie geht es dir"


def brain(text, speaker):
    calls["brain"] += 1
    if text == "boom":
        raise RuntimeError("brain exploded")
    return {"reply": "Mir geht es gut.", "status": "answered"}


def tts(text):
    calls["tts"] += 1
    return b"RIFF....WAVEfake", [{"t": 0.0, "v": "open"}, {"t": 0.1, "v": "closed"}]


srv = sv.make_server(0, stt, brain, tts, flag, on_text=lambda r, t: texts.append((r, t)))
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = "http://127.0.0.1:%d" % port


def req(path, data=None, headers=None, method=None):
    r = urllib.request.Request(B + path, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read(), resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def js(b):
    try:
        return json.loads(b.decode())
    except Exception:
        return None


st, body, hd = req("/")
check("page_served", st == 200 and "text/html" in hd.get("Content-Type", "") and b'id="mic"' in body and b"Machine God" in body, str(st))
check("page_has_no_external_urls", b"http://" not in body.replace(b"http://127.0.0.1", b"") and b"https://" not in body)
st, body, _ = req("/state")
check("state_ok", st == 200 and js(body) == {"blocked": False, "ready": True, "turns": 0}, str(js(body)))
check("unknown_route_404", req("/nope")[0] == 404)
_st, _, _hd = req("/state", headers={"Origin": "http://127.0.0.1:8874"})
check("cors_local_origin", _hd.get("Access-Control-Allow-Origin") == "http://127.0.0.1:8874", str(_hd))
_st, _, _hd = req("/state", headers={"Origin": "https://evil.example"})
check("cors_foreign_origin_refused", "Access-Control-Allow-Origin" not in _hd, str(_hd))
_st, _, _hd = req("/text", method="OPTIONS", headers={"Origin": "http://localhost:8874"})
check("cors_preflight", _st == 204 and "X-Actor" in _hd.get("Access-Control-Allow-Headers", ""), str(_st))

pcm = b"\x10\x00" * 16000
st, body, _ = req("/turn", pcm, {"X-Sample-Rate": "16000"}, "POST")
j = js(body) or {}
check("turn_ok", st == 200 and j.get("heard") == "hallo wie geht es dir" and j.get("reply") == "Mir geht es gut." and j.get("status") == "answered", str(j)[:200])
check("turn_audio_and_visemes", base64.b64decode(j.get("audio_b64", "")) == b"RIFF....WAVEfake" and j.get("visemes") and j["visemes"][0]["v"] == "open")
check("text_posted_before_audio", texts[:2] == [("user", "hallo wie geht es dir"), ("assistant", "Mir geht es gut.")], str(texts))
check("turns_counted", js(req("/state")[1])["turns"] == 1)

before = dict(calls)
st, body, _ = req("/turn", b"\x00\x00" * 10, {"X-Sample-Rate": "16000"}, "POST")
check("silence_does_not_call_brain", st == 200 and js(body)["heard"] == "" and calls["brain"] == before["brain"] and calls["tts"] == before["tts"], str(js(body)))
st, body, _ = req("/text", json.dumps({"text": "wie spät ist es"}).encode(), {"Content-Type": "application/json"}, "POST")
check("typed_text_ok", st == 200 and js(body)["reply"] == "Mir geht es gut." and calls["stt"] == before["stt"] + 1, str(st))
st, body, _ = req("/text", json.dumps({"text": "boom"}).encode(), {"Content-Type": "application/json"}, "POST")
check("exception_is_502_and_server_lives", st == 502 and "error" in (js(body) or {}) and req("/state")[0] == 200, str(st))
check("oversize_413", req("/turn", b"\x00" * (20 * 1024 * 1024 + 10), {"X-Sample-Rate": "16000"}, "POST")[0] == 413)

# confirm route: a spoken action runs only through the owner's click (/confirm, X-Actor owner_gui, never while blocked)
confirms = []
srv2 = sv.make_server(0, stt, lambda t, s: {"reply": "Aktion", "status": "confirm", "action": {"id": "k1", "text": "oeffne den Browser"}}, tts, flag + "2",
                      on_confirm=lambda i, ok: confirms.append((i, ok)) or {"reply": "Erledigt." if ok else "Abgebrochen.", "status": "done" if ok else "cancelled"})
threading.Thread(target=srv2.serve_forever, daemon=True).start()
B2 = "http://127.0.0.1:%d" % srv2.server_address[1]


def req2(path, data=None, headers=None):
    r = urllib.request.Request(B2 + path, data=data, headers=headers or {}, method="POST")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


st, body = req2("/text", json.dumps({"text": "oeffne den Browser"}).encode())
check("action_passed_to_page", st == 200 and (js(body) or {}).get("action") == {"id": "k1", "text": "oeffne den Browser"}, str(body)[:120])
check("confirm_needs_owner_header", req2("/confirm", json.dumps({"id": "k1", "approve": True}).encode())[0] == 403 and confirms == [])
st, body = req2("/confirm", json.dumps({"id": "k1", "approve": True}).encode(), {"X-Actor": "owner_gui"})
check("confirm_runs_on_click", st == 200 and confirms == [("k1", True)] and js(body)["reply"] == "Erledigt." and js(body)["status"] == "done", str(body)[:120])
st, body = req2("/confirm", json.dumps({"id": "k2", "approve": False}).encode(), {"X-Actor": "owner_gui"})
check("cancel_is_passed", st == 200 and confirms[-1] == ("k2", False) and js(body)["status"] == "cancelled")
open(flag + "2", "w").close()
n_conf = len(confirms)
check("confirm_refused_while_blocked", req2("/confirm", json.dumps({"id": "k3", "approve": True}).encode(), {"X-Actor": "owner_gui"})[0] == 403 and len(confirms) == n_conf)
os.remove(flag + "2")
check("no_confirm_route_without_handler", req("/confirm", json.dumps({"id": "k1", "approve": True}).encode(), {"X-Actor": "owner_gui"}, "POST")[0] == 404)
srv2.shutdown()

# filler audio for the thinking pause
fl = [b"RIFFfiller0", b"RIFFfiller1"]
srv3 = sv.make_server(0, stt, brain, tts, flag + "3", fillers=fl)
threading.Thread(target=srv3.serve_forever, daemon=True).start()
B3 = "http://127.0.0.1:%d" % srv3.server_address[1]
with urllib.request.urlopen(B3 + "/filler?n=1", timeout=10) as fr:
    check("filler_served", fr.status == 200 and fr.read() == b"RIFFfiller1" and "audio" in fr.headers.get("Content-Type", ""))
check("filler_404_until_one_exists", req("/filler?n=0")[0] == 404)
srv3.shutdown()

# block switch (VOICE-BLOCK-PASS, server half)
check("block_needs_owner_header", req("/block", json.dumps({"blocked": True}).encode(), {"Content-Type": "application/json"}, "POST")[0] == 403 and not os.path.exists(flag))
check("block_wrong_actor_refused", req("/block", json.dumps({"blocked": True}).encode(), {"X-Actor": "model"}, "POST")[0] == 403 and not os.path.exists(flag))
st, body, _ = req("/block", json.dumps({"blocked": True}).encode(), {"X-Actor": "owner_gui", "Content-Type": "application/json"}, "POST")
check("owner_can_block", st == 200 and js(body) == {"blocked": True} and os.path.exists(flag))
n = dict(calls)
c1 = req("/turn", pcm, {"X-Sample-Rate": "16000"}, "POST")
c2 = req("/text", json.dumps({"text": "hi"}).encode(), {}, "POST")
check("blocked_turn_403_no_models", c1[0] == 403 and c2[0] == 403 and calls == n and (js(c1[1]) or {}).get("error") == "voice_blocked", str(c1[0]))
check("state_says_blocked", js(req("/state")[1])["blocked"] is True)
st, body, _ = req("/block", json.dumps({"blocked": False}).encode(), {"X-Actor": "owner_gui"}, "POST")
check("owner_can_unblock", st == 200 and not os.path.exists(flag))
check("works_again_after_unblock", req("/turn", pcm, {"X-Sample-Rate": "16000"}, "POST")[0] == 200)
if not FAILS:
    print("VOICE-BLOCK-PASS")
srv.shutdown()
finish("VOICE-SERVER-PASS", 27)
