# Bericht fasgwt (Paket D+G), Endbericht 11.12.2026
Volltext, Zahlen, Registrierung mit Hashes: ~/entityos-mgd/docs/72h/FAS-GWT.md (endet mit `FAS_RESULT: SHADOW_READY`).

## Ziel
FAS-GWT (machine-god-v1/organs/fas-gwt) testen, gast-tauglich machen, als zweiten GWT (Schatten) neben mgd_gwt.py einbauen, mit realem Weltzustand, Vergleichslog, Selbstmodell-Entwurf, registriertem 4-Bedingungen-Vergleich auf echten gespeicherten Signalen.

## Messwerte (Beleg)
- FAS-Tests in Wegwerf-Kopie /var/tmp/mgd-fas-test: `tests/run_all.sh` = ECA_ALL_OK, c1..c21 22/22 Exit 0 (fasgwt/testrun-c1-c21.log). Nur stdlib.
- Neue Gast-Tests: test_mgd_fasgwt 12/12, _adapter 8/8, _selfmodel 7/7; bestehende gwt-Tests unverändert grün (50/19/10/20).
- Vergleich (prereg.json, 2500 Beobachtungen je Bedingung, echte Daten: 5001 GRID-Frames, 5000 Turns): v1 KEEP_OLD (C3 gekoppelt = C4 gemischt, Lift 0,85, Flutung 35 Broadcasts/100 Beob.); v2 kalibriert auf Hälfte A, Urteil auf Hälfte B: C3 Lift 2,81 (CI 1,09-5,22), C3-C4 Präzisionsdifferenz CI [+0,03, +0,21], aber nur 6 Treffer, GRID allein besser (Präzision 0,26 vs 0,15), G4 Flackern 0,59 > 0,5 -> KEEP_OLD_GWT_FAS_STAYS_SHADOW.
- Latenz: FAS observe p99 5,9-18 ms (Turn mit ~60 Kandidaten), im Router-Pfad p50 1,9 ms vs Router 4,0 ms; Zündverzögerung 0,7-2,9 s (p50) ist Eigenschaft des FAS-Integrators.

## Geliefert
guest/opt/mgd/{mgd_fasgwt,mgd_fasgwt_adapter,mgd_fasgwt_selfmodel}.py + je test_*.py; fasgwt/{fas/ (byte-identisch), vergleich.py, vergleich_v2.py, prereg*.json, extract_replay.py, replay-data.json.gz, result.json, result_v2.json, testrun-c1-c21.log}; docs/72h/FAS-GWT.md; Patch-Vorschläge docs/72h/berichte/fasgwt-patches/{mgd_gwt_router.patch, mgd-gui.patch, MANIFEST.add}. Live nichts geändert, kein sudo/push/mgd sync, keine bestehende Tabelle angefasst (Test belegt).

## Rückweg
Nichts live; Patches sind Vorschläge. Nach Einbau: MGD_FASGWT_MODE=off oder Patches zurück; State ~/.local/share/mgd/fasgwt und mg72_*-Tabellen.

## Offene Punkte / Grenzen
Replay-Daten kaum unterscheidend und zirkulär (Labels vom alten GWT); Gates fragen nicht nach "besser als GRID allein"; Quellen Hooks/Kamera/Selbstmodell müssen noch liefern; Takt für Zündung fehlt; Entscheidung aktiv/einziger GWT nicht getroffen (Aufsicht nach 24 h).
