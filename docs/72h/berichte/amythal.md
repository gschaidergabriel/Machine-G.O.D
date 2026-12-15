# Bericht amythal (Paket C: Amygdala/ACC/Thalamus) — Etappenbericht

## Etappe 1 (11.12. ~17:30): Ist-Stand, Rust-Crate, Parity
- Live gemessen (Desk 127.0.0.1:8867): /api/amygdala mode=active, appraised 148, alarms 16, warns 15, notes 84, absorbed 30, errors 0, markers 0 (nie gelernt); /api/acc mode=active, ticks 156, conflicts 8, posted 2, events 0; /api/gwt/okulus gate_on=true (Entlastung share 0.209: gesehen 268, gedacht 55, gewoehnt 56); /api/gwt/calibration: used=0/unused=0 bei allen Kinds (kein Ergebnis-Lernsignal vorhanden).
- Selbsttests vor meiner Aenderung: test_mgd_amygdala 39/39, test_mgd_acc 16/16, test_mgd_okulus_thalamus 7/7 PASS.
- Neu: ~/entityos-mgd/amythal/rs (Rust-Crate, std only, cdylib+rlib), guest/opt/mgd/mgd_amythal.py (ctypes-Lader), mgd_thalamus_gate.py (Thalamus-Tor vor Router), Tests test_mgd_amythal.py, test_mgd_thalamus_gate.py.
- Original-Rust-Tests (machine-god-v1, Wegwerfkopie /var/tmp/mgd-amythal-oracle): 14 amygdala + 7 acc + 6 gating = 27 gruen (amythal/oracle/run_oracle.sh).
- Parity (amythal/parity.py): 0 Abweichungen bei 13892 Scan-Vergleichen, 13892 Bewertungen gegen die ORIGINAL-Rust-Amygdala (Python und nativ), 24000 Gate-Aufrufen gegen das ORIGINAL-Rust-Gating (Python und nativ, 40 Seeds, halb Config::neu halb original).
- Fund: Python-Port rundete Scores mit round() (halb-gerade): .1625 -> .162, Rust .163. Behoben in mgd_amygdala.py und mgd_acc.py (_r3).

## Etappe 2 (11.12. ~17:20): Verdrahtung, Kalibrierung, Thalamus-Tor
- Neue Funde (Parity gegen Original-Rust): (a) Rundung half-even statt half-away (.1625 -> .162 statt .163) in mgd_amygdala.py und mgd_acc.py behoben; (b) ACC dominant_channel bei Gleichstand: Python nahm den ersten, Rust (max_by) den letzten: behoben. Beides jetzt 0 Abweichungen (amygdala 13892 Bewertungen, ACC 4000 Ticks, Gating 24000 Aufrufe).
- Neu: mgd_thalamus_gate.py (Tor VOR dem Router, Port von gating.rs, E-PQ thalamic_overload/deprivation, Rueckkanal), mgd_amythal.py (ctypes-Lader, Digest-Wache), Profil-Mechanismus in mgd_amygdala.py (profile.json, Heissnachladen), E-PQ-Ereignisse aus Signalen (outage/security), v7-Haltegesetz (hold_level), v7-Sensitivitaet (sensitivity_from_epq).
- Kalibrierung (Metriken in amythal/METRIKEN.md eingefroren, sha256 siehe frozen.sha): Text-Seite NULL (v1 bleibt), Signal-Seite angenommen (Precision .684 -> .929, FPR .25 -> .042 auf Test, echte Signale Precision .5 -> 1.0).
- Thalamus-Tor auf echten Signalen: 0 von 92 verworfen (Router dedupliziert schon), auf modelliertem Vor-Router-Strom 35.6 % der Wiederholungen entlastet, 0 Alarme verloren.

## Endbericht (11.12. ~17:40)
**Ziel**: Amygdala/ACC/Thalamus verdrahten, kalibrieren, Hotpaths in Rust mit Python-Fallback, Schalter dokumentieren (nicht live schalten). Vollstaendige Zahlen und Befehle: `docs/72h/AMYGDALA-THALAMUS.md` (endet mit `AMY_THAL_RESULT: READY`).

**Messwert vorher -> nachher**
- Parity gegen Original-Rust: vorher 2 unentdeckte Abweichungen (Rundung, ACC-Gleichstand) -> 0 Abweichungen bei 13 892 + 4 000 + 24 000 Vergleichen (`amythal/results/parity.json`).
- Signal-Alarmqualitaet (Test): Precision .684 -> .929, FPR .25 -> .042; echte Signale Precision .40 -> .80; Wiederholungsalarme .219 -> .041 (`results/calibration.json`). Text-Gewichte: NULL.
- Latenz: Lexikon-Scan lang p50 611 -> 98 us; appraise_text kurz 49.7 -> 23.9 us (`results/bench.json`). Thalamus-Gate einzeln in Python schneller als nativ (1.6 vs 3.0 us).
- Thalamus-Tor: echt 0 von 98 verworfen (Router dedupliziert), modelliert vor dem Router 34 % der Wiederholungen entlastet, 0 Alarme verloren (`results/gate_replay.json`).

**Geaenderte/neue Dateien** (Backups `.vor-72h` vorhanden): guest/opt/mgd/{mgd_amygdala.py, mgd_acc.py, test_mgd_amygdala.py, test_mgd_acc.py} geaendert; neu: mgd_amythal.py, mgd_thalamus_gate.py, test_mgd_amythal.py, test_mgd_thalamus_gate.py, lib/libamythal.so; ~/entityos-mgd/amythal/ (rs/, oracle/, parity.py, bench.py, calibrate.py, gate_replay.py, collect_signals.py, gen_lex_rs.py, run_all.sh, METRIKEN.md, data/, results/, dist/, profile.cal1.json); Patches in docs/72h/berichte/amythal-patches/ (01 mgd-gui, 02 MANIFEST). mgd_okulus_thalamus.py und Test unveraendert (7/7 gruen).

**Rueckweg**: Backups `*.vor-72h` zurueckkopieren; im Gast `~/.machine-god/amygdala/profile.json` loeschen (v1 in 10 s), `~/.machine-god/thalamus/AUS`, `~/.machine-god/amythal/AUS`; nichts ist live geschaltet.

**Offen/Grenzen**: .so im Gast ungestartet (nur Symbolversion geprueft); Kalibrierstichprobe klein; Lexikon-Recall auf neue Formulierungen .58; ACC 3 von 7 Kanaelen ohne Sensor; Hintergrundjob `collect_signals.py` (PID 771912, nur lesend, nice 15) laeuft bis ~21:05 weiter; `run_all.sh` rechnet mit mehr Daten neu.

Kurzfassung (3 Zahlen): Parity 0 Abweichungen/41 892 Vergleiche; Signal-FPR .25 -> .042 (Precision .684 -> .929); Scan lang 611 -> 98 us (6.3x).
