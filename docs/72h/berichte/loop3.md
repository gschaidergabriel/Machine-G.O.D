# loop3 (Agent mgd72-loop3), 2026-12-12
Ziel: 16 Forschungskandidaten H20-H35 testbar machen, ins Register, 24-Zyklen-Probelauf auf Host-Kopien, ehrlich auswerten.
Ergebnis: 13 im Register (H33 Messprotokoll ohne Parameter, H34/H35 Rust-UI ausgenommen). Tabelle und Zahlen: docs/72h/LOOP.md Abschnitt LOOP3; Rohprotokoll loop/probe/protokoll-loop3-24.md.
Zahlen: Tests vorher 28 + 18 PASS, nachher 28 + 21 PASS (3 neue loop3-Tests). Probelauf: 24 Zyklen, 24 mal live_unchanged=1; 13 neue: 2 PASS (H27, H22), 1 PASS_UNBESTAETIGT (H26), 5 NULL, 5 HARM.
Beleg-Befehle: `python3 guest/opt/mgd/test_mgd_loop.py`, `python3 guest/opt/mgd/test_mgd_overlay_live.py`, Probe: MGD_LOOP_HOME=loop/probe/state-loop3 MGD_UNIFIED_DB=loop/probe/loop3.db MGD_LOOP_REGISTER=loop/hypothesen.json python3 guest/opt/mgd/mgd_loop.py run --no-propose (24x).
Rueckweg: *.vor-loop3 (mgd_loop_bench.py, hypothesen.json, mgd_loop.py, mgd_overlay_live.py, beide Tests, LOOP.md). Test geaendert: t_pick_order erwartet jetzt H30 als erste (prio 0.1).
Offen/Grenzen: siehe LOOP.md; H33 nicht gebaut; Brier (H22) und "Zeit im Sollbereich" (H26) nicht implementiert; Thalamus nur gelesen, kein Patch.
