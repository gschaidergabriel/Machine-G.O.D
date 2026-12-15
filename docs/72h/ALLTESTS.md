# ALLTESTS (Stand 11.12.2026 ~21:40, Agent mgd72-tests)

ALLTESTS_RESULT: PENDING_WAVE

Offen bis zur Image-Welle der Aufsicht (Patch fertig: berichte/tests-patches/mgd-gui-selftest-brain.patch): `t_brain`, `t_gwt`.
Nur mit eigener/neu gebooteter VM prüfbar (unter MGD_TEST_KEEP_VM=1 = SKIP_LIVE): t_cdaemon, t_eea, t_immune_armed, t_immune_boot, t_immune, t_models, t_roles_live.

## Wie ausführen
- Pytest (Host): `env -u MGD_DB_MIRROR -u MGD_DB_SPOOL_DIR -u MGD_DB_BRIDGE_URL -u MGD_DB_BRIDGE_TOKEN_FILE python3 -m pytest -q -p no:cacheprovider <datei>` (je Datei einzeln). WICHTIG: `python3 datei.py` führt pytest-Tests NICHT aus (leer = scheinbar grün).
- VM-Tests: `MGD_GUI_PORT=8861 MGD_TEST_KEEP_VM=1 bash tests/run_all.sh` (neu: KEEP_VM = nie mgd down/up; intrusive Tests -> SKIP_LIVE, Ergebnis `T_PENDING_VM`). Ohne KEEP_VM startet/stoppt lib.sh die VM.
- Check-Skripte: `python3 tests/<name>_check.py` (letzte Zeile *-PASS/*_OK), voice_* mit Venv `~/omega-voice/venv/bin/python` (existiert hier NICHT).

## Ergebnisse
| Gruppe | Anzahl | Ergebnis | Dauer |
|---|---|---|---|
| guest/opt/mgd/test_mgd_*.py | 74 Dateien (brightdata+mailpage entfernt) | alle grün | ~2 min gesamt (längste: overlay 17 s, gwt 6 s, chat 11 s) |
| sync/test_*.py (cutover 17, dbbridge 22, db_migrate 24, delta 25, pth 3 neu) | 5 | grün | delta 27 s, dbbridge 14 s |
| host/okulus-feed/test_*.py (feed 11, kanaele 7, inhalt 20, e2e_gui/inhalt/kanaele/vorfilter je 1) | 7 | grün | <1 s je |
| Summe pytest-Läufe | 86 Dateien, 978 Tests (+3 pth) | 0 rot | |
| tests/test_mgd_route.py / _chain.py | 26 + 26 | grün | 11 s / 30 s |
| tests/*_check.py ohne Venv (chatgpt_provider/readonly/runner, desk, omnisearch, popup, ui, wa_api, voice brain/core/health/improve/initiative/page/people/reflect/room/server/vocoder_bench) | 21 | PASS | je <5 s |
| tests/bio_check.sh | 1 | BIO_UNITS_OK | 3 s |
| voice_{cogprosody,human,nonverbal,own,run,servermic,speak}_check | 7 | NICHT AUSFÜHRBAR: ~/omega-voice/venv fehlt (Umgebung) | |
| voice_face_check | 1 | ROT, Lieferung fehlt: assets/face.js/face.css existieren nicht (Pixel-Pass entfernte das Banner-Gesicht); Voice-Paket, nicht angefasst | |
| t_*.sh (KEEP_VM) | 29 | grün: app boot collectors config devices epq image nolocal omni omnitab profile settings status stream theme (14); SKIP_LIVE 7; rot nur brain, gwt (Welle) | 140 s (t_brain 121 s Wartefenster) |
| Rust (amythal, rustui, gridv2, fasgwt) | – | anderer Besitzer, nicht ausgeführt | |

Baseline 8 rote t_* -> jetzt 2 (nur Welle). Zusätzlich gefundene rote Pytests (Baseline sagte "2"): chrome_parity (9), walink (1), cutover (1), improver (transient, Mirror-Stub), e2e_gui/inhalt/kanaele/vorfilter (4), chatgpt_readonly_check.
