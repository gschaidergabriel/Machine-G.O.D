"""retina-ohr daemon: mic + system channels -> utterances (speaker id immediately, ASR text when the resident ASR answers) -> self.db + f2_retina_obs,
plus activity sensing and face vector listener. Lowprio. Honors CONSENT / PAUSE / sicht PAUSE. No audio ever touches disk."""
import asyncio, os, queue, sys, threading, time, json
import numpy as np
from . import common, audio, voiceid, activity, reflect, asr as asrmod, persons, faces, traits, fusion, passive

BACKLOG_MAX = 6          # ASR is slow under load: drop oldest un-transcribed utterances beyond this (speaker id + row are already stored)

def echo_flag(mic_pcm, t0, sys_env, max_lag_s=1.5):
    """mic utterance that is probably the desktop's sound leaking into the microphone: envelope correlation with the system channel,
    searched over +-max_lag_s because wall-clock stamps of buffered captures are only roughly aligned."""
    if not sys_env: return False
    n = len(mic_pcm) // 480
    if n < 5: return False
    me = np.sqrt((mic_pcm[:n * 480].reshape(n, 480) ** 2).mean(1))
    if me.std() < 1e-6: return False
    base, lag = int(t0 / 0.03), int(max_lag_s / 0.03)
    best = 0.0
    for L in range(-lag, lag + 1, 2):
        se = np.array([sys_env.get(base + L + i, 0.0) for i in range(n)])
        if se.max() < 0.01 or se.std() < 1e-6: continue
        best = max(best, float(np.corrcoef(me, se)[0, 1]))
    return best > 0.6

def store_row(source, t0, pcm, speaker, score, flags):
    c = common.db()
    cur = c.execute("INSERT INTO utterance(ts,source,text,lang,speaker,score,dur_ms,flags) VALUES(?,?,?,?,?,?,?,?)",
                    (t0, source, None, None, speaker, score, int(len(pcm) / 16), flags))
    c.commit(); rid = cur.lastrowid; c.close()
    common.obs(speaker if source == "mic" else "system_audio", "aeusserung", f"source={source} speaker={speaker} dur_ms={int(len(pcm)/16)}",
               (max(0.05, min(0.95, 0.5 + (score or 0) / 2)) if source == "mic" and speaker != "unknown" else 0.5), evid={"utterance_id": rid, "flags": flags, "score": score},
               key=f"{source}|{speaker}|{'echo' if 'echo' in flags else 'direct'}")
    return rid

async def asr_worker(q, stop):
    sess = {}
    while not stop.is_set():
        try: rid, source, pcm = q.get_nowait()
        except queue.Empty: await asyncio.sleep(0.5); continue
        if q.qsize() > BACKLOG_MAX: continue          # drop: row exists without text
        try:
            if source not in sess:
                sess[source] = asrmod.Session(); await sess[source].open()
            r = await sess[source].transcribe(pcm)
        except Exception as e:
            try: await sess[source].close()
            except Exception: pass
            sess.pop(source, None); r = {"error": type(e).__name__}
        c = common.db()
        if r.get("text") is not None:
            c.execute("UPDATE utterance SET text=?,lang=? WHERE id=?", (r["text"], r.get("lang"), rid))
            # Add language and dialect traits for mic utterances
            if source == "mic":
                ok_active, _ = common.active()
                if ok_active:
                    # Get speaker name from utterance row
                    row = c.execute("SELECT speaker FROM utterance WHERE id=?", (rid,)).fetchone()
                    if row and row[0] and row[0] not in ("unknown", "system"):
                        speaker_name = row[0]
                        # Find person by name
                        person_row = c.execute("SELECT id FROM person WHERE name=?", (speaker_name,)).fetchone()
                        if person_row:
                            pid = person_row[0]
                            lang = r.get("lang")
                            conf = r.get("conf", 1.0)
                            if lang:
                                # Language trait
                                for lcode, lscore in traits.lang_scores(lang, conf).items():
                                    traits.add(pid, "language", lcode, lscore, "asr", evid={"conf": conf})
                                # Dialect traits
                                dialect_map = traits.dialect_scores(r["text"], lang)
                                for dialect, dscore in dialect_map.items():
                                    traits.add(pid, "dialect", dialect, dscore, "asr", evid={"text_snippet": r["text"][:100]})
        else:
            c.execute("UPDATE utterance SET flags=flags||? WHERE id=?", (" asr:" + str(r.get("discarded") or r.get("error")), rid))
        c.commit(); c.close()

def main():
    os.nice(15)
    out = queue.Queue(); asrq = queue.Queue(); stop = threading.Event()
    chans = [audio.Channel("mic", out), audio.Channel("system", out)]
    for ch in chans: ch.start()
    threading.Thread(target=lambda: asyncio.run(asr_worker(asrq, stop)), daemon=True).start()
    threading.Thread(target=faces.listener, args=(stop,), daemon=True).start()
    try:
        from . import camface; threading.Thread(target=camface.run, args=(stop,), daemon=True).start()   # no-op without cameras.json
    except Exception as e: print('camface off:', type(e).__name__, flush=True)
    roots = [os.path.expanduser(p) for p in os.environ.get("RETINA_SELF_ROOTS", "~/repos/github_all").split(":")]
    saves = activity.Saves(roots); tracker = activity.Tracker()
    voice_ts = 0.0; t_act = 0; sys_env = {}; pending = []; t_ref = time.time()
    print("retina-ohr up; consent:", bool(common.consent()), flush=True)
    while True:
        try:
            if pending and time.time() - pending[0][0] > 3.0: _, source, t0, pcm = pending.pop(0)      # mic utterances wait 3 s so the system channel's envelope is in sys_env (echo check)
            else:
                source, t0, pcm = out.get(timeout=1)
                if source == "mic": pending.append((time.time(), source, t0, pcm)); continue
            speaker, score, flags = None, None, ""
            if source == "mic":
                if "echo" not in flags:
                    try:
                        pid, name, sc, action = persons.assign_voice(pcm)
                        if action in ("matched", "created"):
                            speaker, score = name, sc
                            # Extract gender trait from f0
                            ok_active, _ = common.active()
                            if ok_active:
                                gender_scores = traits.f0_gender(pcm)
                                for gender, gscore in gender_scores.items():
                                    traits.add(pid, "gender", gender, gscore, "f0_gender", evid={"median_f0_hz": "estimated"})
                        else:
                            speaker, score = "unknown", 0.0
                    except Exception:
                        speaker, score = "unknown", 0.0
                else:
                    speaker, score = "unknown", 0.0
                if echo_flag(pcm, t0, sys_env):
                    flags += " echo_of_system"
                else:
                    # Non-echo mic utterance: passive owner-voice learning if >= 2.0s speech
                    dur_s = len(pcm) / 16000.0
                    if dur_s >= 2.0:
                        try:
                            passive.learn(pcm, t0)
                        except Exception:
                            pass
                if speaker == common.OWNER: voice_ts = time.time()
            else:
                speaker = "system"
                n = len(pcm) // 480
                for i, e in enumerate(np.sqrt((pcm[:n * 480].reshape(n, 480) ** 2).mean(1))): sys_env[int(t0 / 0.03) + i] = float(e)
                for k in [k for k in sys_env if k < int(t0 / 0.03) - 2000]: del sys_env[k]
                # system-channel speech = other voices: kept as impostor embeddings (vectors only) to calibrate the threshold
                if os.environ.get("RETINA_SELF_IMPOSTORS", "1") == "1": voiceid.add(common.OWNER, pcm, kind="impostor", note="system-channel")
            rid = store_row(source, t0, pcm, speaker, score, flags.strip())
            asrq.put((rid, source, pcm))
        except queue.Empty:
            pass
        if time.time() - t_act > 15:
            t_act = time.time()
            ok, _ = common.active()
            if ok:
                s = activity.sample(saves, time.time() - voice_ts if voice_ts else 1e9)
                tracker.step(s)
        if time.time() - t_ref > 300:
            t_ref = time.time(); reflect.reflect(); fusion.fuse_all()

if __name__ == "__main__":
    main()
