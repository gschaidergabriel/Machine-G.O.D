#!/usr/bin/env python3
"""mgd_inventory: measure the host side (hooks, skills, organs/modules/services) against the guest (guest/opt/mgd/*, hooks/*, ~/mgd/stage/home-mg) and print one
markdown table per group: Host-Funktion | Guest-Aequivalent | Status | Begruendung. READ-ONLY on the host (no DB write, no service call, no sensor data).
Static analysis, NOT a runtime proof: every status carries its reason. Status words: portiert | fehlt | nur Host-Hardware | braucht lokales Modell | nicht portierbar (Begruendung).
  mgd_inventory.py [--group hooks|skills|star|dirs|services|konfig|all] [--stage ~/mgd/stage/home-mg]"""
import json, os, re, subprocess, sys

HOME = os.path.expanduser("~")
HOST_HOME = (os.environ.get("MGD_HOST_HOME") or HOME).rstrip("/")   # home of the host account whose hooks were ported
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
GUEST_OPT = os.path.join(REPO, "guest", "opt", "mgd")
STAGE = os.path.expanduser("~/mgd/stage/home-mg")
for i, a in enumerate(sys.argv):
    if a == "--stage":
        STAGE = os.path.expanduser(sys.argv[i + 1])
sys.path.insert(0, HERE)
import localmodel as lm  # noqa: E402

HW = re.compile(r"(?i)(pw-play|paplay|aplay|canberra|/dev/video|v4l2|xdotool|wmctrl|gsettings|gdbus|notify-send|bluetoothctl|\badb\b|/dev/snd|pipewire|wpctl|nvidia-smi|"
                r"xrandr|wl-copy|xclip|libinput|/sys/class|dconf|org\.gnome|gnome-shell|rtsp://|onvif|ffplay|/dev/input|tailscale|cec-client)")
HOSTNET = re.compile(r"(/var/lib/entityos|/opt/clayverse|/var/lib/microclay|/var/lib/clay|192\.168\.\d+\.\d+|127\.0\.0\.1:(?:18490|8490|8081|8317|8200|8788)|\.last-resort|/opt/smarthome)")


def read(p, n=400_000):
    try:
        return open(p, encoding="utf-8", errors="replace").read(n)
    except OSError:
        return ""


def files_of(p):
    if os.path.isfile(p):
        return [p] if p.endswith((".py", ".sh")) else []
    out = []
    for dp, dn, fn in os.walk(p):
        dn[:] = [d for d in dn if d not in ("__pycache__", "node_modules", ".git", "backups", "state", "run", "tests") and "bak" not in d and "backup" not in d]
        out += [os.path.join(dp, f) for f in fn if f.endswith((".py", ".sh")) and ".bak" not in f and not f.startswith("test_")]
    return out[:400]


def flags(path):
    fs = files_of(path)
    txt = "\n".join(read(f) for f in fs)
    return {"files": len(fs), "lines": txt.count("\n"), "hw": sorted(set(m.group(0).lower() for m in HW.finditer(txt)))[:5],
            "model": sorted(set(x.lower() for x in lm.scan_text(txt)))[:4], "hostnet": sorted(set(m.group(0) for m in HOSTNET.finditer(txt)))[:3]}


def staged(rel):
    return os.path.exists(os.path.join(STAGE, rel))


# manual knowledge: element -> (guest equivalent, status, reason). Everything else gets a rule-based status from the static flags.
GUEST = {
    "okulus": ("guest/opt/mgd/mgd_okulus.py + mgd_okulus_thalamus.py", "portiert", "Einheit VORSTUFEN, eigener Test"),
    "vorraum": ("mgd_vorstufe.py + mgd_vorstufe_sinne.py (Denk-Vorstufe); vorraum.py als UPS-Hook staged", "portiert", "Vorstufe = Kern des Vorraums; Free-Frank-Chat/frei_worker nicht (Pool-Kaskade ersetzt durch Omnipool)"),
    "kamerad": ("guest/opt/mgd/mgd_kamera.py", "portiert", "Einheit KAMERAS (Frames nur im RAM, nach aussen Text/Zahlen)"),
    "gwt": ("mgd_gwt.py + mgd_gwt_router.py + mgd_gwt_hook.py + mgd_gwt_immune.py + mgd_bio_*", "portiert", "GWT-Port, Router, Immunsystem, Bio-Mechanismen, Tests gruen (GATES.md)"),
    "frank3_gwt": ("mgd_gwt.py", "portiert", "Go-OMEGA-Port; star/frank3_gwt.py staged zusaetzlich"),
    "immunsystem": ("guest/opt/mgd/mgd-immune.py", "portiert", "Port von star/immunsystem.py"),
    "titan_claude": ("guest/opt/mgd/hooks/titan/titan_mx.py + titan/native.py (+ staged star/titan_claude)", "portiert", "deterministischer Kompiler, KEIN Modell (Befund im Bericht)"),
    "memory_inject": ("mgd_rl2.py + mgd_gwt_hook.py (Abruf in den Zug)", "portiert", "Abruf-Injektion macht der GWT-Hook mit RL2"),
    "uu_query": ("mgd_rl2.py q", "portiert", "Abruf-Frage; Gast-Retrieval ist RL2"),
    "uu_abruf": ("mgd_rl2.py (Abruf)", "teilweise portiert", "uu_* fragt die Host-Wissens-Sammlung; Gast-Abruf = RL2 ueber die VM-DB"),
    "uu_pool": ("-", "nicht portierbar (Pool-Schluessel/Cooldowns liegen im Omnipool am Host)", "Schluesselverwaltung ist Sache des Omnipools"),
    "pool_wache": ("-", "nicht portierbar (Pool-Schluessel/Cooldowns liegen im Omnipool am Host)", "gleiche Begruendung"),
    "merke": ("staged star/merke.py + hooks/von_gabriel/hooks/merke_spur.py", "portiert", "Spur-Version fuer die VM"),
    "stern": ("staged star/stern.py (+ stern_core, stern_zyklus)", "portiert", "kopiert, im Gast-settings.json registriert (Sync-Stand)"),
    "stern_core": ("staged star/stern_core.py", "portiert", "kopiert"),
    "stern_zyklus": ("staged star/stern_zyklus.py", "portiert", "kopiert"),
    "raum_takt": ("staged star/raum_takt.py", "portiert", "Raum-Takt in der VM-DB"),
    "raum_sicht": ("hooks/von_gabriel/hooks/raum_sicht.py", "portiert", "diese Einheit"),
    "geheimnis_muster": ("hooks/von_gabriel/hooks/geheimnis_muster.py + staged", "portiert", "Redaktion"),
    "frank_profile": ("-", "nicht portierbar (privat)", "profile.db (Kontakte/Chats) bleibt am Host; Andreas' Privates nicht in den GRID/Gast"),
    "grid_packet_bridge": ("-", "nicht portierbar (Netzgrenze)", "GRID-Zwilling (Tunnel) zu Gabriels Rechner; VM hat restrict=on, nur Omnipool-Forward"),
    "grid_antrieb": ("mgd_eea_grid.py + mgd_gwt_router.py (eigenes Gast-GRID)", "portiert", "Gast hat eigenes GRID; Host-GRID-Zwilling bleibt am Host"),
    "harness_aider": ("-", "nicht portierbar (Fremd-Harness)", "Aider/Crush sind Fremdprogramme mit eigenen Schluessel-/Modellpfaden; Gast-Harness ist machine-god-core"),
    "harness_aider_knopf": ("-", "nicht portierbar (Fremd-Harness)", "dito"),
    "harness_crush": ("-", "nicht portierbar (Fremd-Harness)", "dito"),
    "harness_crush_knopf": ("-", "nicht portierbar (Fremd-Harness)", "dito"),
    "harness_crush_standalone": ("-", "nicht portierbar (Fremd-Harness)", "dito"),
    "crush_modell_rechte": ("-", "nicht portierbar (Fremd-Harness)", "dito"),
    "claude_cli_shim": ("-", "nicht portierbar (Host-Shim)", "ersetzt den Host-Claude-Aufruf; Gast hat gebuendeltes claude + Relay 127.0.0.1:8799"),
    "perception_control": ("mgd_vorstufen_arm.py (Schalter der Vorstufen)", "portiert", "Wahrnehmungs-Schalter"),
    "modell_profile": ("mgd_roles.py", "portiert", "Rollen/Modellprofile der Gratis-Modelle im Gast"),
    "local_bridge_daemon": ("-", "braucht lokales Modell", "Bruecke zu lokalem Modell-Server; per VM-Regel ausgeschlossen"),
    "gespraechsmodus": ("-", "nur Host-Hardware", "Sprachmodus (Mikrofon/Lautsprecher des Hosts); Sprachschicht des Gasts = Einheit VOICE"),
    "realtime_gespraech": ("-", "nur Host-Hardware", "Echtzeit-Sprache (Audio-Geraete des Hosts)"),
    "frank_voice_lite": ("-", "nur Host-Hardware", "Sprachein-/-ausgabe am Host"),
    "voice_backend_groq_piper": ("-", "braucht lokales Modell", "Piper-TTS lokal; die Sprachschicht ist ausdruecklich erlaubt, laeuft aber ueber die Einheit VOICE"),
    "voice_llm_free": ("mgd_omni.py ask", "portiert", "LLM-Teil = Omnipool"),
    "voice_loop_core": ("-", "nur Host-Hardware", "Audio-Schleife am Host"),
    "voice_outcome_events": ("-", "nur Host-Hardware", "Audio-Ereignisse am Host"),
    "voice_retrieval": ("mgd_rl2.py", "portiert", "Abruf = RL2"),
    "voice_session_capsule": ("-", "nur Host-Hardware", "Sprach-Sitzungskapsel (Host-Audio)"),
    "frank_chatgpt_terminal": ("mgd_chrome.py / mgd_browser.py (eigener Chrome im Gast bzw. Host-Bruecke)", "nur Host-Hardware", "ChatGPT ueber den Host-Chrome; im Gast nur ueber die Chrome-Bruecke"),
    "frank_chatgpt_terminal_remote": ("mgd_chrome.py / mgd_browser.py", "nur Host-Hardware", "dito"),
    "frei_gespraech": ("mgd_chat.py (Chat-Kanal ueber Omnipool)", "portiert", "Free-Gespraech = Chat ueber den Omnipool"),
    "cognition_scout": ("-", "nicht portierbar (Netzgrenze + GitHub-Token)", "ruft arXiv-/GitHub-API direkt und braucht einen GitHub-Token (Geheimnis); am Host ebenfalls nur einmal gelaufen, kein Daemon (Sicherheitsdurchsicht offen)"),
    "ccdiet": ("staged star/ccdiet.py", "portiert", "Kontext-Diaet, nur Text"),
    "ziel_bruecke": ("staged star/ziel_bruecke.py", "portiert", "kopiert"),
    "modules": ("-", "-", "(Unterordner einzeln)"),
    "heal": ("staged star/heal/frank_heal.py + mgd-immune.service", "portiert", "Code kopiert; Timer am Host, Gast heilt ueber das Immunsystem"),
    "swm": ("staged star/swm/", "portiert", "kopiert, observe-Hook registriert"),
    "team": ("staged star/team/", "portiert", "kopiert; team_stop_hook am Host ebenfalls nicht registriert"),
    "tools": ("staged star/tools/", "portiert", "kopiert (frank3_status, hintergrund, grid_werkzeug_puls, ...)"),
    "frankfree": ("mgd_chat.py + mgd_roles.py", "portiert", "Free-Frank = Omnipool-Chat und Rollen im Gast"),
    "gesperrt": ("-", "-", "(Sperrliste, Daten)"),
    "grid10": ("staged star/modules/grid10/", "portiert", "kopiert; liest die VM-DB (leeres Schema, kein Host-Verlauf)"),
    "hist": ("staged star/modules/hist/ (kogstop)", "portiert", "kopiert; merke_spur ruft kogstop"),
    "organs": ("staged star/modules/organs/", "portiert", "kopiert"),
    "retrieval_layer": ("staged star/modules/retrieval_layer/", "portiert", "kopiert; Titan-Quelle geschuetzt"),
}
DIR_NOTES = {
    "powercontext-pilot": ("mgd_omni.py (frank_mund/mund_route/mund_say/groq_say), hooks/freezwang, hooks/pool_gate", "teilweise portiert", "pc_* (Buero, Popups, Handoff, Health) sind Host-Desktop-Werkzeuge; Gast hat mgd_popup.py"),
    "frank-grid": ("-", "nicht portierbar (Netzgrenze)", "GRID-Server + Zwilling mit Gabriels Rechner (Tunnel), DR-Schluessel; Gast hat eigenes GWT/EEA-GRID"),
    "andreas-claude": ("hooks/andreas_claude/bin/{brain,hooks,letzte-chats}.py", "teilweise portiert", "Gehirn-DB-Hooks portiert; bin/{backup,vault,index_files,run_ocr,make_boot,handoff} sind Host-Betrieb"),
    "orchestrator": ("hooks/orchestrator/{ledger,agenten,runner}.py + 5 Hooks", "portiert", "Ledger in ~/.claude/orchestrator der VM; Runner-Timer braucht systemd --user (VM: nur Plan im Ledger)"),
    "udb": ("hooks/udb/{bruecke,udb_hook,abruf/zustand}.py", "teilweise portiert", "Bruecke + Hook portiert; cli.py/pruefe.py/karte/pflege/schnappschuesse = Wartung der 800-MB-Host-DB"),
    "von-gabriel": ("hooks/von_gabriel/hooks/{merke_spur,raum_sicht_hook,raum_sicht,geheimnis_muster}.py", "teilweise portiert", "Rest (rollback_db, skills-manifest, auto_compact, binance_rule_hook, gefuehl) im Stage-Baum oder Host-Betrieb"),
}


def rule_status(rel, fl):
    if fl["model"]:
        return ("-", "braucht lokales Modell", "statischer Fund: " + ", ".join(fl["model"]))
    if fl["hw"]:
        return ("-", "nur Host-Hardware", "Hardware-/Desktop-Bezug: " + ", ".join(fl["hw"]))
    if staged(rel):
        extra = ("; Host-Pfade: " + ", ".join(fl["hostnet"])) if fl["hostnet"] else ""
        return ("staged " + rel, "portiert", "Code kopiert (Pfade Host-Home -> /home/mg), keine Modell-/Hardware-Funde%s" % extra)
    return ("-", "fehlt", "nicht im Stage-Baum (Sync-Filter: Geheimnis-Name, >3 MB oder Pfad ausserhalb ~/.claude)")


def row(host, guest, status, why):
    return "| %s | %s | %s | %s |" % (host, guest, status, why)


def lookup(stem):
    if stem in GUEST:
        return GUEST[stem]
    if stem.startswith("f2wp1207_"):
        return ("staged star/" + stem + ".py", "portiert", "kopiert (Organ-Router/O08B/ChatGPT-Organ); O08B-Sidecar und ChatGPT-Organ brauchen Host-Chrome bzw. Modell (am Host frank3.o08b.mode=off)")
    return None


def group_star():
    out = []
    base = os.path.join(HOME, ".claude", "star")
    skip = re.compile(r"(^\.|\.bak|\.backup|\.log|\.jsonl|\.png|__pycache__|^backups$|^state$|^run$|^daten$|retrieval_health|local_bridge_state|ccdiet_state|^test_|^RAUM_TAKT)")
    for n in sorted(os.listdir(base)):
        if skip.search(n):
            continue
        p = os.path.join(base, n)
        stem = n[:-3] if n.endswith(".py") else n
        if os.path.isfile(p) and not n.endswith((".py", ".sh")):
            continue
        if stem == "modules":
            continue
        fl = flags(p)
        rel = os.path.join(".claude", "star", n)
        k = lookup(stem)
        g, s, w = k if k else rule_status(rel, fl)
        if k and g.startswith("staged") and not staged(rel) and s == "portiert":
            s, w = "fehlt", "laut Tabelle gestaged, Datei fehlt im Stage-Baum"
        out.append(row("star/%s (%d Dateien, %d Z.)" % (n, fl["files"], fl["lines"]), g, s, w))
    for n in ("grid10", "hist", "organs", "retrieval_layer"):
        fl = flags(os.path.join(base, "modules", n))
        g, s, w = GUEST[n]
        out.append(row("star/modules/%s (%d Dateien, %d Z.)" % (n, fl["files"], fl["lines"]), g, s, w))
    return out


def group_dirs():
    out = []
    for n, (g, s, w) in DIR_NOTES.items():
        p = os.path.join(HOME, n) if os.path.isdir(os.path.join(HOME, n)) else os.path.join(HOME, ".claude", n)
        fl = flags(p)
        out.append(row("~/%s (%d Dateien, %d Z.)" % (os.path.relpath(p, HOME), fl["files"], fl["lines"]), g, s, w))
    pp = os.path.join(HOME, "powercontext-pilot")
    pc = {"frank_mund": "mgd_omni.py ask", "mund_route": "mgd_omni.py models", "mund_say": "mgd_omni.py ask", "groq_say": "mgd_omni.py ask"}
    for f in sorted(os.listdir(pp)):
        if not f.endswith((".py", ".sh")) or ".bak" in f or f.startswith("test_"):
            continue
        stem = f[:-3]
        fl = flags(os.path.join(pp, f))
        if stem in pc:
            g, s, w = pc[stem], "portiert", "Gratis-Mund = Omnipool-Aufruf (Pool-Kaskade lebt im Omnipool am Host)"
        elif stem.startswith(("retina_", "rf_")):
            g, s, w = "-", "nicht portierbar (Retina-Regel/Host-Waechter)", "Fremd-Retina-Sperre und SSH-Waechter gehoeren dem Host; im Gast gilt dieselbe Regel ueber das Retina-Tor"
        elif stem in ("pc_organ4b", "pc_organ_core"):
            g, s, w = "mgd_pool_router.py (text/verdichten) + mgd_rl2.py (Wissen) -> Modell ueber Omnipool", "portiert (Modell durch Omnipool ersetzt)", "Host: lokales 4B (llama-server) als Routine-Arbeiter mit Pool-Rueckfall; Gast: gleiche Aufgabe, aber jeder Aufruf geht an den Omnipool"
        elif stem == "pc_popup":
            g, s, w = "mgd_popup.py", "nur Host-Hardware", "oeffnet ein xterm-Fenster per wmctrl am Host-Desktop; Gast-GUI hat eigene Popups"
        elif stem == "pc_light_exec":
            g, s, w = "mgd_omni.py ask", "portiert", "Prompt -> kleines Free-Modell -> Text = Omnipool-Aufruf"
        elif stem in ("pc_pool", "pc_wissen", "pc_q"):
            g, s, w = "mgd_omni.py / mgd_rl2.py / mgd_pool_router.py", "portiert", "Free-Pool + Wissensabruf + Lese-SQL: Omnipool und RL2 im Gast"
        elif stem.startswith("pc_") or stem in ("wait_ready", "bubble"):
            g, s, w = "-", "nicht portierbar (Netzgrenze)", "Buero = Kanal zwischen mehreren Rechnern (PowerContext-Server/ssh, a/laptop/omega); der Gast hat nur den Omnipool-Forward. Brueckenbau ueber den Host waere ein eigener Auftrag"
        else:
            g, s, w = rule_status("powercontext-pilot/" + f, fl)
        out.append(row("powercontext-pilot/%s" % f, g, s, w))
    return out


def group_services():
    out = []
    r = subprocess.run(["systemctl", "--user", "list-units", "frank*", "--all", "--no-legend", "--no-pager", "--plain"], capture_output=True, text=True)
    mapping = {
        "frank-anzeige": ("mgd-gui.service (GUI)", "portiert", "Anzeige = GUI des Gasts"),
        "frank-brain-chatgpt": ("-", "nur Host-Hardware", "ChatGPT ueber den Host-Chrome"),
        "frank-bubble": ("mgd_chat.py + GUI-Chat-Tab des Gasts", "nur Host-Hardware", "Frank-Chat-Fenster (Tk) mit Profilbildern/Dreifachklick am Host-Desktop; Gast-Chat laeuft in der GUI"),
        "frank-bubble-klick": ("mgd_overlay.py (Klick-Welle im Gast-Overlay)", "nur Host-Hardware", "globaler Mausklick-Zaehler am Host (Dreifachklick)"),
        "frank-grid-bridge": ("-", "nicht portierbar (Netzgrenze)", "GRID-Bruecke Host<->ChatGPT/Brave"),
        "frank-grid-standby": ("-", "nicht portierbar (Netzgrenze)", "GRID-Standby fuer den Zwilling"),
        "frank-grid-zwilling-maco": ("-", "nicht portierbar (Netzgrenze)", "Zwilling mit Gabriels Rechner"),
        "frank-sichtsatz": ("mgd_okulus.py (Sehtext)", "portiert", "Sichtsatz = Retina-Text -> Okulus"),
        "frank-db-probe": ("mgd-pulse.service + mgd-immune.service", "portiert", "DB-Pruefung = DB-Pulse + Immunsystem im Gast"),
        "frank-db-snapshot": ("-", "nicht portierbar (Host-Betrieb)", "Snapshots der 800-MB-Host-DB"),
        "frank-db-snapshot-stuendlich": ("-", "nicht portierbar (Host-Betrieb)", "dito"),
        "frank-db-wache": ("mgd-pulse.service", "portiert", "DB-Wache = DB-Pulse"),
        "frank-heal": ("mgd-immune.service (Selbstheilung)", "portiert", "Heilung = Immunsystem"),
        "frank-snapshot": ("-", "nicht portierbar (Host-Betrieb)", "Repo-Schnappschuss des Hosts"),
        "frank3-improver": ("guest/opt/mgd/mgd_improver.py + guest/mgd-improver.service/.timer", "portiert", "gebaut in dieser Einheit (Seed der Lookup-Konstanten + Lauf des gestagten Tools, Test test_mgd_improver.py); Timer-Aktivierung braucht 1 Zeile in image/inject.py"),
    }
    seen = set()
    for line in r.stdout.splitlines():
        u = line.split()[0] if line.split() else ""
        k = re.sub(r"\.(service|timer)$", "", u)
        if not u or k in seen:
            continue
        seen.add(k)
        g, s, w = mapping.get(k, ("-", "fehlt", "kein Eintrag"))
        out.append(row("systemd --user: %s (.service/.timer)" % k, g, s, w))
    return out


def group_hooks():
    import mgd_hooks_settings as S
    s = json.load(open(os.path.join(HOME, ".claude", "settings.json")))
    try:
        stg = json.load(open(os.path.join(STAGE, ".claude", "settings.json")))
    except OSError:
        stg = {}
    stc = {h.get("command", "") for gs in (stg.get("hooks") or {}).values() for g in gs for h in g["hooks"]}
    out = []
    for ev, gs in s.get("hooks", {}).items():
        for g in gs:
            for h in g["hooks"]:
                c = h["command"]
                short = re.sub(r"^(FRANK3_DATA=\S+ )?python3 (-[ISE]+ )*", "", c.replace(HOST_HOME + "/", "~/"))[:84]
                nm = S.map_command(c)
                gc = c.replace(HOST_HOME, "/home/mg")
                if nm and "stop_sound" in nm:
                    st, ge, w = "nur Host-Hardware (Entscheidung portiert)", nm, "Ton: VM hat keine Soundkarte; Entscheidungslogik laeuft, Marker ~/.mgd/hooks/stop-sound.log"
                elif nm and "titan" in nm:
                    st, ge, w = "portiert", nm, "Modell: keines (deterministisch), siehe Abschnitt Titan-MX"
                elif nm:
                    st, ge, w = "portiert", nm, "diese Einheit, Probelauf in test_mgd_hooks.py"
                elif gc in stc:
                    st, ge, w = "portiert", "bereits im Gast-settings.json (mgd_sync)", "Stand Sync 8.12."
                else:
                    st, ge, w = "fehlt", "-", "weder gemappt noch im Stage-settings"
                out.append(row("%s%s: `%s`" % (ev, ("/" + g["matcher"][:20].replace("|", "/")) if g.get("matcher") else "", short.replace("|", "/")), ge.replace("|", "/")[:90], st, w))
    return out


def group_skills():
    out = []
    host = os.path.join(HOME, ".claude", "skills")
    for n in sorted(os.listdir(host)):
        p = os.path.join(host, n)
        if not os.path.isdir(p):
            continue
        md = read(os.path.join(p, "SKILL.md"), 60000)
        fl = flags(p)
        alltxt = md + "".join(read(f, 60000) for f in files_of(p))
        tools = sorted(set(re.findall(r"(?:~|\$HOME|%s)/(?:bin|\.local/bin)/[\w.-]+" % re.escape(HOST_HOME), alltxt)))
        tools = [x for x in tools if ".bak" not in x]
        hw = sorted(set(m.group(0).lower() for m in HW.finditer(md)))[:3]
        in_stage = os.path.isdir(os.path.join(STAGE, ".claude", "skills", n))
        mod = fl["model"]
        if not in_stage:
            g, s, w = ("-", "nicht portierbar (Geheimnis-Filter)", "Name enthaelt 'cookie': der Sync laesst Cookie-/Token-Dateien absichtlich weg (Skill richtet Browser-Cookies des Hosts ein)") if "cookie" in n else ("-", "fehlt", "nicht im Stage-Baum")
        elif mod:
            g, s, w = "Stage-Kopie (Fund markiert)", "braucht lokales Modell", "statischer Fund: " + ", ".join(mod) + " (LOCAL_MODEL_EXCLUDED: kept, flagged)"
        elif tools:
            g, s, w = "Stage-Kopie des Skill-Texts", "teilweise portiert", "ruft Host-Werkzeuge, die nicht im Gast liegen: " + ", ".join(tools[:3]) + (" ..." if len(tools) > 3 else "")
        elif hw or fl["hw"]:
            g, s, w = "Stage-Kopie", "nur Host-Hardware", "Skill bedient Host-Geraete/Chrome/Handy: " + ", ".join(sorted(set(hw + fl["hw"]))[:3])
        else:
            g, s, w = "Stage-Kopie", "portiert", "Text-Skill, keine Hardware-/Modell-Funde"
        out.append(row("skill `%s`" % n, g, s, w))
    return out


def group_konfig():
    import sqlite3
    c = sqlite3.connect("file:%s?mode=ro" % os.path.join(HOME, ".local", "share", "agentzero", "unified.db"), uri=True, timeout=3)
    out = []
    for k, v in c.execute("SELECT schluessel, wert FROM star_konfig WHERE schluessel LIKE 'frank3.%' ORDER BY 1"):
        organ = k.split(".")[1]
        if organ == "herz":
            g, s, w = "-", "nicht portierbar (Herz archiviert/aus)", "Host: herz.mode=off, v7-Import: Herz archiviert"
        elif organ == "o08b":
            g, s, w = "-", "braucht lokales Modell", "O08B-Sidecar (lokales Modell), Host: mode=off"
        elif organ == "gwt":
            g, s, w = "mgd_gwt_hook.py (Modus per GUI-Schalter)", "portiert", "Wert am Host: %s" % str(v)[:12]
        elif organ == "titan_claude":
            g, s, w = "hooks/titan/titan_mx.py liest den Modus aus star_konfig der VM-DB", "portiert", "Wert am Host: %s; fehlt die Zeile in der VM-DB, gilt der Code-Default (shadow)" % str(v)[:12]
        elif organ == "kognition":
            g, s, w = "merke_spur.py `_kog_stop` liest den Schluessel aus der VM-DB", "portiert", "Wert am Host: %s; ohne Zeile in der VM-DB bleibt kogstop im Schatten" % str(v)[:12]
        elif organ in ("reflector", "improver", "strain", "mathlab", "swm", "grid", "grid_v2", "kill"):
            g, s, w = "staged star/tools + star/modules (liest star_konfig der VM-DB)", "portiert", "Wert am Host: %s; in der VM nur mit migrierter Zeile (sonst Code-Default)" % str(v)[:12]
        else:
            g, s, w = "-", "fehlt", "kein Eintrag"
        out.append(row("star_konfig `%s` = %s" % (k, str(v)[:14]), g, s, w))
    return out


GROUPS = {"hooks": group_hooks, "skills": group_skills, "star": group_star, "dirs": group_dirs, "services": group_services, "konfig": group_konfig}
HEAD = "| Host-Funktion | Guest-Aequivalent | Status | Begruendung |\n|---|---|---|---|"


def main():
    a = sys.argv[1:]
    g = a[a.index("--group") + 1] if "--group" in a else "all"
    for name in (GROUPS if g == "all" else [g]):
        print("\n### Gruppe %s\n\n%s" % (name, HEAD))
        for r in GROUPS[name]():
            print(r)


if __name__ == "__main__":
    main()
