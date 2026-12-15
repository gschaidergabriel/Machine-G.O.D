"""retina-ich: consent, enrolment, status, preferences, forget. One user (Gabriel), one machine."""
import argparse, json, os, sys, time, subprocess
import numpy as np
from . import common, voiceid, prefs, reflect, persons, fusion, traits, passive

def rec_mic(seconds):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "pulse", "-i", "@DEFAULT_SOURCE@", "-t", str(seconds), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.int16).astype(np.float32) / 32768

def main():
    a = argparse.ArgumentParser(prog="retina-ich")
    s = a.add_subparsers(dest="c", required=True)
    s.add_parser("consent-grant").add_argument("--by", default="Gabriel")
    s.add_parser("consent-revoke"); s.add_parser("pause"); s.add_parser("resume"); s.add_parser("status")
    e = s.add_parser("enrol-voice"); e.add_argument("--clips", type=int, default=6); e.add_argument("--seconds", type=int, default=8)
    s.add_parser("voice-stats"); vv = s.add_parser("voice-verify"); vv.add_argument("--seconds", type=int, default=6)
    v = s.add_parser("pref-say"); v.add_argument("key"); v.add_argument("value")
    s.add_parser("pref-list")
    d = s.add_parser("pref-del"); d.add_argument("--id", type=int); d.add_argument("--key")
    s.add_parser("reflect"); s.add_parser("staging")
    r = s.add_parser("rollback"); r.add_argument("id", type=int)
    sd = s.add_parser("staging-del"); sd.add_argument("--id", type=int); sd.add_argument("--all", action="store_true")
    pr = s.add_parser("promote"); pr.add_argument("id", type=int)
    f = s.add_parser("forget"); f.add_argument("what", choices=["voice", "face", "prefs", "utterances", "all"])
    pl = s.add_parser("person-list")
    ps = s.add_parser("person-show"); ps.add_argument("id", type=int)
    prn = s.add_parser("person-rename"); prn.add_argument("id", type=int); prn.add_argument("name")
    pn = s.add_parser("person-note"); pn.add_argument("id", type=int); pn.add_argument("trait"); pn.add_argument("value"); pn.add_argument("score", type=float)
    s.add_parser("person-lens").add_argument("id", type=int)
    pd = s.add_parser("person-del"); pd.add_argument("id", type=int)
    co = s.add_parser("claim-owner"); co.add_argument("person_id", type=int)
    s.add_parser("passive-status")
    bs = s.add_parser("bridge-setup"); bs.add_argument("url", nargs="?", default="http://127.0.0.1:8861")
    cf = s.add_parser("claim-owner-face"); cf.add_argument("person_id", type=int)
    ca = s.add_parser("camera-add"); ca.add_argument("name"); ca.add_argument("url", help="rtsp://... or 'auto' for the local webcam"); ca.add_argument("--fps", type=float, default=1.0)
    on = s.add_parser("owner-name"); on.add_argument("name")
    x = a.parse_args()
    if x.c == "consent-grant":
        os.makedirs(common.STATE, mode=0o700, exist_ok=True)
        json.dump({"granted_by": x.by, "ts": time.time(), "scope": "mic,system-audio,voice-id,face,activity; local only"}, open(common.CONSENT, "w")); print("consent recorded")
    elif x.c == "consent-revoke":
        try: os.remove(common.CONSENT)
        except OSError: pass
        print("consent revoked (sensing stops; use 'forget all' to delete data)")
    elif x.c == "pause": open(common.PAUSE, "w").close(); print("paused")
    elif x.c == "resume":
        try: os.remove(common.PAUSE)
        except OSError: pass
        print("resumed")
    elif x.c == "status":
        ok, why = common.active(); c = common.db()
        print(json.dumps({"active": ok, "why": why, "voice": voiceid.stats(), "utterances": c.execute("select source,count(*) from utterance group by 1").fetchall(),
                          "prefs": c.execute("select status,count(*) from pref group by 1").fetchall(), "faceprints": c.execute("select count(*) from faceprint").fetchone()[0]}))
    elif x.c == "enrol-voice":
        if not common.consent(): sys.exit("no consent: run consent-grant (Gabriel only)")
        print(f"Enrolment: {x.clips} clips x {x.seconds}s. Speak normally (read anything aloud). Audio stays in RAM; only embeddings are stored.")
        ok = 0
        for i in range(x.clips):
            print(f"clip {i+1}/{x.clips}: speak now...", flush=True); pcm = rec_mic(x.seconds)
            e = np.sqrt((pcm[:len(pcm) // 480 * 480].reshape(-1, 480) ** 2).mean(1))
            if np.percentile(e, 90) < 0.02: print(f"  too quiet (p90 rms {np.percentile(e, 90):.4f} < 0.02): speak louder/closer, skipped"); continue   # room noise is not a voice
            r = voiceid.add(common.OWNER, pcm, note=f"enrol-clip-{i+1}"); ok += bool(r); print("  stored" if r else "  too little speech, skipped")
        common.obs(common.OWNER, "stimme_angelernt", f"{ok} clips", 1.0 if ok >= 3 else 0.3, evid={"backend": voiceid.DEFAULT_BACKEND}, key="voice-enrol", explicit=ok >= 3)
        print(json.dumps(voiceid.stats()))
    elif x.c == "voice-verify":
        print("speak now..." , flush=True); pcm = rec_mic(x.seconds)
        e = np.sqrt((pcm[:len(pcm) // 480 * 480].reshape(-1, 480) ** 2).mean(1))
        print(f"level p90 rms {np.percentile(e, 90):.4f}", "(too quiet to judge)" if np.percentile(e, 90) < 0.02 else "")
        print("result (label, score, threshold):", voiceid.verify(pcm))
    elif x.c == "voice-stats": print(json.dumps(voiceid.stats()))
    elif x.c == "pref-say": prefs.state(x.key, x.value); print("confirmed")
    elif x.c == "pref-list":
        for r in prefs.listing(): print(r)
    elif x.c == "pref-del": print("deleted", prefs.delete(x.id, x.key))
    elif x.c == "reflect": print(json.dumps(reflect.reflect()))
    elif x.c == "staging":
        for r in reflect.listing(): print(r)
    elif x.c == "rollback": print(reflect.rollback(x.id))
    elif x.c == "promote": print(reflect.promote_explicit(x.id))
    elif x.c == "staging-del": print("deleted", reflect.delete(x.id, x.all))
    elif x.c == "person-list":
        for r in persons.list_persons():
            print(r)
    elif x.c == "person-show":
        c = common.db()
        person = c.execute("SELECT id,name,kind,created,last_seen,n_voice,n_face,note FROM person WHERE id=?", (x.id,)).fetchone()
        c.close()
        if not person:
            print("not found")
        else:
            print(f"id={person[0]} name={person[1]} kind={person[2]} created={person[3]:.0f} last_seen={person[4]:.0f} n_voice={person[5]} n_face={person[6]} note={person[7]}")
            # Vec counts per backend/modality
            c = common.db()
            vecs = c.execute("SELECT backend,modality,count(*) FROM personvec WHERE person_id=? GROUP BY backend,modality", (x.id,)).fetchall()
            c.close()
            if vecs:
                for backend, modality, count in vecs:
                    print(f"  vecs: {backend}/{modality}={count}")
            # Traits summary
            summary = traits.summary(x.id)
            if summary:
                print("  traits:")
                for trait, data in summary.items():
                    print(f"    {trait} (sharpness={data['sharpness']:.3f}):")
                    for value, mean_score, n, posterior in data["values"]:
                        print(f"      {value}: mean={mean_score:.3f} n={n} posterior={posterior:.3f}")
            else:
                print("  traits: (none)")
    elif x.c == "person-rename":
        ok = persons.rename(x.id, x.name)
        print("renamed" if ok else "not found")
    elif x.c == "person-note":
        c = common.db(); c.execute("INSERT INTO prior(person_id,trait,value,score,ts,source) VALUES(?,?,?,?,?,?)", (x.id, x.trait, x.value, x.score, common.now(), "described")); c.commit(); c.close(); print("noted (tentative prior)")
    elif x.c == "person-lens":
        for t, res in fusion.fuse(x.id).items():
            for r in res: print(t, r)
    elif x.c == "person-del":
        ok = persons.delete_person(x.id)
        print("deleted" if ok else "not found")
    elif x.c == "claim-owner":
        # Explicit path for machines without face signal: copy auto person's voice vectors to owner voiceprint
        c = common.db()
        # Get the auto person's voice vectors
        rows = c.execute("SELECT backend, vec FROM personvec WHERE person_id=? AND modality='voice'", (x.person_id,)).fetchall()
        if not rows:
            print("no voice vectors for that person")
            c.close()
            sys.exit(1)
        # Add each vector to owner voiceprint via voiceid.add-equivalent insertion
        for backend, vec_blob in rows:
            vec = np.frombuffer(vec_blob, np.float32)
            c.execute("INSERT INTO voiceprint(who,ts,backend,dim,vec,kind,note) VALUES(?,?,?,?,?,?,?)",
                      (common.OWNER, common.now(), backend, len(vec), vec_blob, "enrol", "claim-owner"))
        c.commit(); c.close()
        persons.delete_person(x.person_id)
        print(f"claimed owner: moved {len(rows)} voice vectors from person {x.person_id} to {common.OWNER}")
    elif x.c == "claim-owner-face":
        c = common.db()
        rows = c.execute("SELECT backend, vec FROM personvec WHERE person_id=? AND modality='face'", (x.person_id,)).fetchall()
        if not rows: c.close(); sys.exit("no face vectors for that person")
        for backend, blob in rows:
            c.execute("INSERT INTO faceprint(who,ts,backend,dim,vec,note) VALUES(?,?,?,?,?,?)", (common.OWNER, common.now(), backend, len(blob) // 4, blob, "claim-owner-face"))
        c.commit(); c.close(); persons.delete_person(x.person_id)
        print(f"claimed owner face: moved {len(rows)} face vectors from person {x.person_id} to {common.OWNER}")
    elif x.c == "camera-add":
        os.makedirs(common.STATE, mode=0o700, exist_ok=True); pth = os.path.join(common.STATE, "cameras.json")
        try: cams = json.load(open(pth))
        except Exception: cams = []
        cams = [k for k in cams if k.get("name") != x.name] + [{"name": x.name, "url": x.url, "fps": x.fps, "enabled": True}]
        json.dump(cams, open(pth, "w")); os.chmod(pth, 0o600); print("camera", x.name, "added (url not shown); effective after service restart")
    elif x.c == "bridge-setup":
        from . import bridge
        ids = bridge.setup(x.url); print("registered (blocked until approved in the Devices page):", ids)
    elif x.c == "owner-name":
        common.set_owner(x.name); print("owner is now", common.OWNER)
    elif x.c == "passive-status":
        status = passive.get_status()
        print(json.dumps({"passive_clips": status, "total": sum(status.values())}))
    elif x.c == "forget":
        c = common.db(); t = {"voice": ["voiceprint"], "face": ["faceprint", "drift"], "prefs": ["pref"], "utterances": ["utterance"], "all": ["voiceprint", "faceprint", "drift", "pref", "utterance", "staging", "reflection"]}[x.what]
        for tb in t: c.execute(f"DELETE FROM {tb}")
        c.commit(); c.close(); print("deleted tables:", t, "(f2_retina_obs rows from quelle=retina_self are removed too)")
        u = __import__("sqlite3").connect(common.UNIFIED, timeout=30); u.execute("DELETE FROM f2_retina_obs WHERE quelle='retina_self'" if x.what in ("all", "voice", "prefs") else "SELECT 1"); u.commit(); u.close()

if __name__ == "__main__": main()
