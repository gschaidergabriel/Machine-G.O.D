# Welle 1 (mgd72-welle1): Image-Kopie, Probe, Daten-Carry, Tausch-Skript

Stand 2026-12-11 22:25. Live-VM (eos-vm), `~/mgd/eos/rootfs-mgd.img` (mtime 11.12. 09:28 unveraendert, Skript-Check `EXPECT_LIVE_MTIME` besteht) und `~/mgd/data.img` wurden NICHT angefasst. Kein mgd down/up/sync.

## WICHTIGSTER BEFUND (vor dem Tausch klaeren)
**`/api/gwt/status` liefert in der Welle1-VM `{"ok": false, "error": "ProgrammingError: SQLite objects created in a thread ..."}`; die FAS-GWT-Schatten-Seite funktioniert nur aus einem Thread.**
- Beleg (echter Boot der Welle1-Kopie mit Kopie der Brain-Platte, GUI im Gast, systemd, kein Netz): alte Kopie `rootfs-mgd.img` -> `/api/gwt/status` 200 mit `mode: active` (6 von 6 Aufrufen); Welle1 -> 6 von 6 `ok:false`. `/api/thalamus`, `/api/gwt/vergleich`, `/api/gwt/vorfilter`, `/api/amygdala`, `/api/acc` liefern 200.
- Traceback (GUI-Instanz im Gast mit Trace-Wrapper): `mgd-gui.py:159 gwt_status -> mgd_fasgwt_adapter.py:105 Duo.status -> mgd_fasgwt.py:293 FasGwt.status -> self.ws.db.execute(...)` -> `sqlite3.ProgrammingError`. Ursache: `fasgwt/fas/workspace.py:14` `self.db=sqlite3.connect(path)` (Standard `check_same_thread=True`); der FasGwt wird in dem Thread gebaut, der zuerst `gwt_router()` aufruft, der Server (ThreadingHTTPServer + Sammler-Threads) benutzt ihn aus anderen Threads. Folgen: (1) `/api/gwt/status` kaputt (Regression gegenueber heute), (2) `Duo.tick()/post/cycle` fangen die Ausnahme still (`errors += 1`), d. h. der FAS-Vergleich (`mg72_gwt_vergleich`) verliert Zeilen aus fremden Threads; das alte GWT bleibt heil (Fail-open).
- Warum die Host-Tests es nicht sahen: auf dem Host patcht `mgd_db.pth` global `sqlite3.connect` (Bridge-Shim, `install.<locals>.patched`); im Gast gibt es das nicht.
- Gepruefte Behebung (nicht im Repo angewendet, Besitz fremd): `check_same_thread=False` im Workspace-Connect. Im Gast gemessen: mit dieser Aenderung 3 von 3 Aufrufe `/api/gwt/status` 200 `mode: active`. Patch: `/var/tmp/mgd-welle1-fix-workspace.patch` (eine Zeile, `fasgwt/fas/workspace.py`). Alle Zugriffe laufen in FasGwt unter `self._lock`; die `explain`-Lesepfade (mgd_fasgwt.py 266-287) laufen ohne Lock, nur lesend.
- Danach noetig: `python3 image/inject_welle.py ~/mgd/eos/rootfs-mgd.welle1.img --fresh` (Kopie neu), Verify-Skript + Probe erneut. Das Tausch-Skript `check` bemerkt nichts davon; der `post`-Schritt `gwt/status` faengt es ab.

## 1. Vorab
- `mem-guard` rc 0; Platte 166 GB frei (>=30 GB ok).
- Host-Tests (JSON, alle rc 0, 0 FAIL): gwt_router 19, gwt 50, fasgwt 12, fasgwt_adapter 8, fasgwt_selfmodel 7, loop 28, grid_v2 11, amythal 7, thalamus_gate 17, amygdala 47, acc 17 PASS.
- `test_mgd_hooks.py` auf dem Host rc 1 (5 FAIL: pool_router_gate, freezwang, merke_spur, raum_sicht = fehlende Tabellen in der Host-Spiegel-DB, frank3_reentry); im Gast **22/22 PASS** (dort mit Schema-DB). Host-Umgebung, nicht Welle1.
- `py_compile mgd-gui.py mgd_sync.py inject_welle.py`: ok.

## 2. Image-Kopie
`python3 image/inject_welle.py ~/mgd/eos/rootfs-mgd.welle1.img --fresh`: `injecting 228 files, 3 links (1167 debugfs commands), skipped (source missing): 1` -> `WELLE_INJECTED`. SKIP_MISSING_SRC `/opt/mgd/bin/mg-pulse` (bekannt, Image behaelt alte Binaerdatei), DUP `mgd_see.py`.
- Verifikation (`/var/tmp/mgd-welle1-verify.py <img>`): jedes MANIFEST-Ziel per `debugfs cat` md5 == Quelle, Modus == MANIFEST, uid/gid 0: **`verified 228 bad 0`**. `e2fsck -fn` rc 0 (397664/1048576 Bloecke, 15227/262144 Inodes).
- Link `/etc/systemd/system/timers.target.wants/mgd-loop.timer -> ../mgd-loop.timer` (Inode 15227, Typ symlink). Auch `mgd-dbd.service` in multi-user.target.wants. mgd-kamera ist (schon vor Welle1, 10.12.) aktiviert verlinkt.
- Verzeichnisse angelegt: `/opt/mgd/lib` (libamythal.so), `/opt/mgd/loop` (mgd_loop_bench.py, hypothesen.json), `/opt/mgd/fasgwt_lib/fas` (18 py + codebook.json), `/opt/mgd/output-styles` (frankenstein-kern.md).

## 3. Wegwerf-Boot-Probe (`WELLE_IMG=...welle1.img WELLE_GUEST_FILE=/var/tmp/mgd-welle1-guest.py python3 tools/welle_probe.py`; Skript nur per Env angepasst, plus Zusatzpruefungen in /var/tmp/mgd-welle1-guest.py; qemu `mgd-welleprobe`, eigenes Overlay, `-nic none`, Test-data-Platte)
- 107 PASS. Neue Pruefungen alle PASS: `ctypes_libamythal` (CDLL laedt), `loop_timer_linked`, `dbd_service_linked`, `sdverify:mgd-loop.service/.timer` (systemd-analyze verify rc 0), `compile:` von pool_regel.py, chatgpt_tor_vm.py, mgd_loop, grid_v2, amythal, thalamus_gate, fasgwt*, `import_new_modules` (inkl. `fas`), `kern_files_present`.
- Gast-Tests PASS: test_mgd_loop 28, fasgwt 12, fasgwt_adapter 8, fasgwt_selfmodel 7, grid_v2 11, amythal 7, thalamus_gate 17, gwt 50, gwt_router 19, gwt_hook 10, gwt_immune 20, hooks 22/22, amygdala 47, acc 17, see, see_screen.
- Hooks-Probe (Gast): `PROBE 60 hooks: OK=60, BLOCK=0, ERR=0, TIMEOUT=0, BADJSON=0` (altes Image: OK=58, BLOCK=2). Die letzte Zeile der Probe ist die LOGFEHLER-Liste (12 Fehlerzeilen: `unable to open database file` / `unified.db not found` im leeren Test-Home) -> der Probe-Check `hooks_probe` zeigt deshalb FAIL, das ist Probe-Umgebung (keine unified.db im Test-Home), kein Hook-Fehler.
- 3 bekannte/umgebungsbedingte FAIL, nicht Welle1: `test_mgd_db.py` (pytest fehlt im Image), `test_mgd_vorstufen_arm.py::unarmed_hook...` (nimmt Host an, wie in welle-image.md), `kamera_inert_not_enabled` (mgd-kamera ist seit 10.12. im Live-Image aktiviert; auch auf der alten Kopie FAIL).
- **Systemd-Boot** (Overlays auf Welle1-Image, Test-data.img, Kopie der Brain-Platte; Befehle ueber `systemd.run=`): `systemctl is-active mgd-loop.timer` = active, naechster Lauf in 13 min; `mgd-loop.timer`/`mgd-improver.timer` gelistet; mgd-brain, mgd-pulse (mit echter Brain-Platte) active; `systemctl --failed` leer; /home/mg = vdb, .brain = vdc. (Mit leerer Test-Brain-Platte faellt mgd-pulse aus: Testartefakt.)
- GUI im Gast (Port 8851): `/health`, `/api/config` (hooks 60, claude_md true), `/api/thalamus` (`seen/relayed/...`), `/api/gwt/vergleich` (`rows.post`, `post_alt_us`), `/api/gwt/vorfilter`, `/api/amygdala`, `/api/acc`, `/api/immune`, `/api/kamera/status` 200. **`/api/gwt/status` FAIL, siehe oben.**

## 4. Daten-Carry `sync/mgd-data-carry`
`export <old data.img> <outdir> [--dry]` (nur lesend, debugfs), `import <new data.img> <outdir> [--dry] [--force-owner N]`, `list`.
- Traegt: `.claude/projects` (alle Sitzungs-jsonl + memory), `.claude/{orchestrator,udb,plugins,backups}`, `.claude/star/{ccdiet_state,ccdiet_log.jsonl,daten,vorraum/run,titan_claude/(db,state),Logs}`, `.machine-god` (immune, chat.jsonl, vorfilter, retina, okulus, gwt-vorstufe, vorstufen), `.mgd` (gwt, kamera, hooks, andreas-brain.db, browser_consent.json), `.local/share/{mgd,frank3,machine-god,swm}`, `.local/state`, `.config/machine-god`, `workspace`.
- Nie: `.secret`, `.brain`, `lost+found`, `sessions`/`session-env`/`shell-snapshots` (prozessgebunden), `*.key *.vault *.pem db.token kamera.json *passphrase* *tresor*`, `__pycache__`. Outdir 0700, manifest 0600.
- Import schreibt NUR Fehlendes (Ahnen zuerst), bestehende Datei/Verzeichnis wird nie angefasst (auch kein `mkdir` auf Bestehendes: debugfs verliert dabei Inodes, siehe Kommentar in inject_welle.py). mtime/atime werden wiederhergestellt (`sif @epoch`; Claude sortiert Sitzungen nach mtime). **Abweichung vom Auftrag:** Besitzer = der im Export erfasste (normal 1000:1000; die immune-Dateien gehoeren im Gast root:root und bleiben so); `--force-owner 1000` erzwingt 1000.
- Test (Kopien, nichts Live): `cp --sparse=always` live data.img -> `~/mgd/data.img.welle1-alt` (+ e2fsck -fy nur auf der Kopie), Testimage `~/mgd/data.img.welle1` = `mke2fs -d` aus `~/mgd/stage/home-mg` + Sync-Symlinks/Flags unter fakeroot (wie `build_data_image`, ohne .secret). Export: 52 Verzeichnisse, 1199 Dateien, 20,5 MB, `EXPORT_DONE files=1199 bad=0`; kein `.secret/.key/.vault` im Export. Import: `mkdir 33, write 268, symlink 0, already present 950`, `e2fsck -fn rc=0`, `IMPORT_DONE`.
- Vergleich (Export des Neu-Images gegen Manifest des Alt-Images): `old_entries 1251, missing 0, added_files 268, added_md5_equal 268, meta_diff 0 (uid/gid/mode), mtime_equal 268, preexisting_kept_equal_stage 931, preexisting_changed 0`. 34 Sitzungs-jsonl alt == 34 neu; immune.db/-wal/-shm root:root; chat.jsonl 83659 Byte mtime identisch. Zweiter Import: `already present 1251`, nichts zu tun (idempotent). Neu-Image boot im Systemd-Test mit `/home/mg/.claude/projects/-home-mg-workspace` = 37 Eintraege, immune-Dateien vorhanden.
- Grenzen: Die 931 vorhandenen Dateien (u. a. Stage-Versionen von `star/daten`, memory, kamera/register.json) bleiben die frischen aus dem Sync, nie ueberschrieben (Auftrag). `kamera/register.json`-Freigaben aus der VM gehen deshalb nicht zurueck, falls sich seit dem Sync etwas geaendert hat (die Stage baut sie neu aus targets.json mit approved). Nur Fast-Symlinks (<60 Zeichen) werden getragen (im Test: 0 Symlinks). Export aus laufendem Image ist absturzkonsistent; im Tausch-Skript wird nach `mgd down` exportiert. SQLite-WAL-Paare (immune) werden als drei Dateien kopiert, nach `mgd down` konsistent.
- `.secret` im Gast stimmt (md5 db.token, vault, kamera.json, omni.key) mit `~/mgd/secret/*` ueberein: `mgd sync` verliert dort nichts (Stand 11.12. 22:00). Aendert Gabriel/Andreas den Tresor nur in der VM, vorher sichern.

## 5. Tausch-Skript `sync/welle1-tausch.sh` (nicht ausgefuehrt; `bash -n` ok; `check` und `post` gegen Live trocken getestet)
Aufrufe: `check` (Vorpruefung: Rueckweg-Dateien duerfen nicht existieren, Live-mtime, >=20 GB, e2fsck Kopie, mem-guard), `swap`, `post`, `rollback`. Reihenfolge von `swap`:
1. `mgd down`
2. `mv rootfs-mgd.img -> .vor-welle1`, `mv data.img -> data.img.vor-welle1`
3. `cp --sparse=always --reflink=auto rootfs-mgd.welle1.img -> rootfs-mgd.img`
4. `mgd-data-carry export data.img.vor-welle1 /var/tmp/mgd-welle1-carry-swap`
5. `mgd sync` (braucht keine MGD_-Variable: Stage ~/mgd/stage, schreibt `~/mgd/data.img` neu; die Datei muss vorher weg sein, deshalb Schritt 2; `mgd-hooks-apply` ist nicht mehr noetig, `filter_settings` mergt die 22 Hooks selbst)
6. `mgd-data-carry import data.img ...` (erst `--dry`, dann echt, dann zweiter `--dry` muss `mkdir 0, write 0` melden), e2fsck, Sitzungszahl alt/neu, mgd-loop-Link im Image
7. `mgd up`
8. Warten bis `http://127.0.0.1:8861/api/config` antwortet (max 300 s), Desk 8867 pruefen.
`post`-Pruefungen (curl auf 8861): `/api/config` (hooks>=60, claude_md), `/api/gwt/status` (kein error, mode), `/api/thalamus`, `/api/gwt/vergleich`, `/api/gwt/vorfilter` (mund+verlauf true), `/api/amygdala`, `/api/acc`, `/api/immune`, `/api/kamera/status`, `/health` (omnibrain true). Gegen die heutige Live-VM: 8 PASS, 2 FAIL (thalamus, vergleich = erst mit Welle1 da; Beweis, dass der Test unterscheidet).
mgd-loop.timer im Gast: ueber die GUI nicht pruefbar (der Terminal-Tab `/ws` ist eine interaktive Machine-God-Sitzung, kein Shell). Belege: Link im Image (debugfs), im Gast-Test der Systemd-Boot (`is-active`), und ~17 min nach `mgd up`: `python3 ~/entityos-mgd/sync/mgd_dbclient.py sql "select zyklus,ts_iso,hyp_id,verdict from mg72_loop order by zyklus desc limit 3"` (>= 1 Zeile).
Rollback: `welle1-tausch.sh rollback` = `mgd down; mv rootfs-mgd.img -> rootfs-mgd.img.welle1-fehl-HHMM; mv data.img -> data.img.welle1-neu-HHMM; mv .vor-welle1 zurueck; mgd up`; Gast-Aenderungen seit dem Tausch bleiben nur in `data.img.welle1-neu-*`. Manuell: gleiche 4 mv.
Ausfalldauer (Schaetzung, `mgd sync` nicht gemessen, da verboten): down ~2 s; cp sparse 4 GB ~10-30 s (reflink: sofort); export ~1 s; sync ~1-3 min (100 MB / 5000 Dateien + mke2fs 8 GB sparse, Test-Build in 20 s); import ~3 s; Boot bis GUI ~100 s (Systemd-Test: GUI nach 2 min aktiv, Probe-Boot Konsole 80-100 s) + omnibrain. Gesamt ca. 4-7 min VM aus; Host-Dienste (Desk, Okulus-Feed, wache) laufen weiter, `vm.aus` verhindert das Wache-Neustarten.

## Risiken
1. Der FAS-Thread-Fehler (oben) vor dem Tausch beheben (1 Zeile) und Image neu bauen; sonst ist `/api/gwt/status` kaputt.
2. `mgd sync` selbst ist ungemessen (nur seine Teile). Rueckweg: .vor-welle1-Dateien.
3. Der Carry holt nichts zurueck, was `mgd sync` selbst frisch erzeugt (z. B. kamera/register.json), siehe Grenzen.
4. Der mgd-loop (alle 2 h) schreibt in die Gast-DB (mg72_loop, protokoll.md) und kann per Omnipool einen Kandidaten erfragen; Unit hat IPDeny=any ausser localhost, MemoryMax 600M, CPUQuota 60 %. Erstlauf 15 min nach Boot. Beobachten.
5. `mg-pulse` Binaerdatei bleibt die alte (Quelle fehlt am Host).
6. Probe-Boots nutzten eine Kopie der Brain-Platte (3,7 GB, aus dem laufenden Zustand, nur in qcow2-Overlay veraendert); geloescht.

## Dateien (Besitz)
`~/mgd/eos/rootfs-mgd.welle1.img` (Kopie, 4 GB sparse), `~/mgd/data.img.welle1` (Test-Neu-Image mit Carry), `~/mgd/data.img.welle1-alt` (Kopie des Live-data.img), `sync/mgd-data-carry`, `sync/welle1-tausch.sh`, `/var/tmp/mgd-welle1-{verify.py,guest.py,guest2.py,probe.log,probe-live.log,fix-workspace.patch,workspace.py.fixed,carry-out,boot/}` (Reste: `/var/tmp/mgd-welle1-x`, `-build`, `-gt`, `-carry-new` wegen Loesch-Sperre, je < 150 MB, entfernbar).

## NACHTRAG 22:50 - Wiederholung nach dem Fix (check_same_thread=False, Image von der Aufsicht neu gebaut)
- Image: `/var/tmp/mgd-welle1-verify.py` -> `verified 228 bad 0`; `debugfs cat /opt/mgd/fasgwt_lib/fas/workspace.py` enthaelt `check_same_thread`. Live-Image-mtime unveraendert (1796977713).
- Systemd-Boot (Overlays, Brain-Kopie, kein Netz): `/api/gwt/status` 12 von 12 Aufrufen 200, kein `error`, `mode` gesetzt, `fasgwt`-Teil vorhanden (`errors 0`, Schluessel errors/rows/fas/tick). `/api/thalamus`, `/api/gwt/vergleich`, `/api/amygdala`, `/api/acc` 200 ohne error. `mgd-loop.timer` active, `mgd-brain` active, `systemctl --failed` leer. Brain-Kopie und Overlays danach geloescht.
- Wegwerf-Probe (`welle_probe.py` + Zusatzchecks): 107 PASS, identische 4 bekannte Nicht-Welle1-FAIL wie vorher (hooks_probe-Logzeile/leere Test-DB, kamera_inert, test_mgd_db ohne pytest, vorstufen_arm). Log `/var/tmp/mgd-welle1-probe2.log`.
- Befund "gwt/status kaputt" ist damit behoben. **GO** fuer den Tausch (`sync/welle1-tausch.sh check && swap && post`), Vorbehalt: `mgd sync` selbst ungemessen, Rueckweg `rollback`.
