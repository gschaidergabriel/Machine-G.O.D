# Amygdala, ACC, Thalamus: Ist, Differenzen, Kalibrierung, Rust-Hotpath, Schalter (Paket C, Stand 11.12.2026 ~17:30)

Alles hier ist gemessen; Befehle stehen bei jeder Zahl. Reproduzierbar mit `~/entityos-mgd/amythal/run_all.sh` (schreibt `amythal/results/`). Nichts davon wurde live geschaltet (Image-Welle und GUI-Patch macht die Aufsicht).

## 0. Kurzfassung (die drei wichtigsten Zahlen)
1. **Parity 0 Abweichungen** gegen die ORIGINAL-Rust-Organe von machine-god-v1: 13 892 Amygdala-Bewertungen, 4 000 ACC-Ticks, 24 000 Thalamus-Gate-Aufrufe (Python-Port UND native Bibliothek). Dabei zwei echte Fehler des Python-Ports gefunden und behoben (Rundung half-even statt half-away; ACC-Gleichstand nahm den ersten statt den letzten Kanal).
2. **Signal-Kalibrierung** (Test-Hälfte, vorher eingefrorene Metriken): Precision .684 -> .929, Falschalarmrate .25 -> .042, echte Router-Signale Precision .40 -> .80 (4 echte Alarme, Recall 1.0 bleibt), Wiederholungsalarme nach Gewöhnung .219 -> .041. Text-Seite: NULL (v1 bleibt).
3. **Rust-Hotpath**: Lexikon-Scan langer Nachrichten p50 611 µs -> 98 µs (6,3x), ganze `appraise_text` kurz p50 49,7 -> 23,9 µs (2,1x), lang 1088 -> 320 µs (3,4x). Thalamus-Gate einzeln: Python (1,6 µs) ist SCHNELLER als der ctypes-Aufruf (3,0 µs); nativ lohnt nur im Stapel (6 Signale 6,9 -> 5,2 µs). Das Gate läuft deshalb standardmäßig in Python.

## 1. Live-Ist (gemessen 11.12. 16:45 und 17:25 über Desk 127.0.0.1:8867)
| Organ | Datei | Zustand live | Beleg |
|---|---|---|---|
| Amygdala | `mgd_amygdala.py` + `mgd_amygdala_lex.py` | **active** (kein Flag gesetzt), Lexikon 561, Marker 0 (nie gelernt), Fehler 0 | `curl -s 127.0.0.1:8867/api/amygdala`: 16:45 appraised 148, alarms 16, warns 15, notes 84, absorbed 30, compound 1; nach VM-Neustart 17:25: appraised 27, errors 0 |
| ACC | `mgd_acc.py` | **active**, 7 Kanäle, 4 gefühlt (vigilance, body, prediction, identity), 3 ohne Sensor (mood, coherence, activity), 16:45 ticks 156, conflicts 8, posted 2, events 0 | `/api/acc` |
| Thalamus (Okulus) | `mgd_okulus_thalamus.py` | Gewöhnungstor an (`gate_on true`): 7 911 Vorstufen-Schritte, 6 199 ausgelassen (78,4 %), 110 Bursts, 136 bedeutsam | `/api/gwt/okulus`, DB `select count(*),sum(ausgelassen),sum(burst),sum(bedeutsam) from okulus_vorstufe` |
| Thalamus als Tor VOR dem Router | (fehlte) | **nicht vorhanden** bis jetzt; neu: `mgd_thalamus_gate.py` | siehe 4 |
| E-PQ | Gefühl-Hooks, Sink `epq_event_sink` in `mgd-gui.py` | Amygdala (Text) und ACC feuern über denselben Sink; der Router-Verbraucher `epq` (immune.unit_down, omni.backend) wird von NIEMANDEM abgeholt (`grep '"epq"' mgd-gui.py`) | siehe 3 |
| Router-Kalibrierung | `/api/gwt/calibration` | alle Kinds used=0/unused=0: es gibt KEIN Ergebnis-Lernsignal aus echten Antworten, daher Kalibrierung gegen Gold-Daten statt gegen Ausgang | `/api/gwt/calibration` |

Echter Fund am Live-Strom: sechs `okulus.inhalt`-Meldungen wie "Vorschlag für ein Mittagessen am Sonntag" standen als **WARN threat** (Salienz .632) in `/api/amygdala` unter `active`: Severity .6 des Inhaltsurteils wurde mit Kind-Gewicht .9 als Bedrohung gelesen. Das ist der Hauptfehler, den die Kalibrierung behebt.

Selbsttests vor meiner Arbeit: amygdala 39/39, acc 16/16, okulus_thalamus 7/7. Jetzt: amygdala 47/47, acc 17/17, okulus_thalamus 7/7, thalamus_gate 17/17, amythal 7/7 (`amythal/results/test_mgd_*.json`).

## 2. Differenzliste Python-Port (MGD) vs Rust (machine-god-v1) vs Go (v7 omega_*)
| Merkmal | MGD Python (vorher) | Rust v1 | Go v7 | Stand jetzt |
|---|---|---|---|---|
| Lexikon 561, n-Gramme bis 6, Negation x.6/x.25, Verstärker x1.3, Schwellen .25/.50/.75 | ja | ja | ja (561 eigene Tabelle) | gleich, bitgenau (Parity) |
| Somatische Marker, 30-Tage-Zerfall, Abschwächen, Auslöschung | ja | ja | **nein** (bewusst weggelassen) | ja |
| Rundung der Scores auf 3 Stellen | half-even (FEHLER) | half-away | half-away | **behoben** (half-away) |
| Signal-Lexikon (Ausfall, Sicherheit, Dringlichkeit, Geld-Flag) und Signalpfad (Salienz, Neuheit, Gewöhnung, Konvergenz) | ja (nur MGD) | nein | nein | ja, jetzt per Profil kalibrierbar |
| E-PQ-Ereignis aus Text | ja | ja | ja (nur Urgency >= .1) | ja |
| E-PQ-Ereignis aus Signalen (Ausfall/Sicherheit) | **fehlte** | nein | nein | **neu** (nur beim Alarm-Beginn: outage block -> system_error, warn -> system_warning, security -> threat_detected, 30 s Rate-Limit; Schalter `EPQ_SIGNALS_AUS`) |
| Empfindlichkeit aus E-PQ (`0.35 - vigilance*.08 + mood*.04`, 0.15..0.60) | fehlte | nein | ja | **neu**, standardmäßig AUS (`sensitivity_fn`); Messung: kein Effekt bis .45, bei .60 Recall .58 -> .49, also bleibt aus |
| Halte-Riegel (60 s voll, dann exp(-(a-60)/120), Horizont 300 s) | fehlte | nein | ja (OE-04) | **neu** als `hold_level` im Status (Anzeige); der Router-TTL (600 s) bleibt die Abgabe |
| ACC: 7 Kanäle, Gratton, 2 Ereignisse je Tick, Cooldown 600 s | ja | ja | nein (kein ACC) | gleich; **Fehler behoben**: `dominant_channel` bei Gleichstand = LETZTER (Rust `max_by`), Rundung half-away |
| Thalamus Okulus: smallH GC1 + Hash-Encoder | ja, host-original | nein | nein | unverändert (Test gegen Host-Original grün) |
| Thalamus-Gating (Kanal-Gain: base x (1-.8 habit) x Aufmerksamkeit(Modus) x Vigilanz x Neuheit/Burst x (1+Feedback) x Vorhersagefehler, Relais >= .25, Aufwärmen 5, Rückkanal +.15/-.05) | **fehlte** | gating.rs (12 Kanäle, 7 Modi, Erholung + strenger Burst) | 5 Kanäle, 2 Modi, v2: Overload/Deprivation | **neu**: Python-Port (Referenz) + Rust, 12 Kanäle, 7 Modi |
| Thalamus-Ausnahmen (Breakthrough/Override) | -- | echtes Signal + Flanke + 300 s Cooldown | organ_failure_bypass, threat_bypass | Veto-Kinds ab sev .5 und jedes Signal ab sev .8 werden nie gegatet (gemessen, siehe 4) |
| E-PQ thalamic_overload / thalamic_deprivation | fehlte | in epq.rs vorhanden, nicht im Gating gefeuert | ja (v2: >=3 Kanäle gain>.7; 1800 Aufrufe, Cooldown 2 h) | **neu** im Tor (Schatten zählt, aktiv feuert) |
| Router-Kanäle `amygdala.alarm` (veto), `amygdala.prio`, `acc.conflict`, Absorption, Entwarnung | ja | -- | -- | unverändert |
| Gewichte aus Messung | Ingenieursschätzung | -- | -- | **kalibriert** (siehe 5) |

## 3. Verdrahtung (was jetzt zusammenhängt)
- **Amygdala-Ausgänge -> Router**: unverändert und live (`amygdala.alarm` Veto-Lane sev >= .8 unterbricht; `amygdala.prio` Kandidat; Originale werden absorbiert). Neu: derselbe Router kann mit dem Thalamus-Tor umhüllt werden (Patch 01), die Amygdala und der ACC posten dann durch das Tor (Alarme sind ausgenommen).
- **E-PQ**: Text (5 Ereignisse) + ACC (`acc_*_conflict`) wie bisher; neu aus Signalen (`system_error`, `system_warning`, `threat_detected`, nur beim Beginn eines Alarms) und aus dem Thalamus (`thalamic_overload`, `thalamic_deprivation`, Sentiment neutral). Alle über denselben Sink `epq_event_sink` (Schalter `EPQ_AUS` schaltet alle ab). Der tote Router-Verbraucher `epq` bleibt unberührt (ein Abholer würde doppelt feuern).
- **Thalamus-Gating als eigenes Tor vor dem Router**: `mgd_thalamus_gate.Gate` hat die Signatur von `Router.post` und reicht alles andere (`inbox`, `cycle`, `absorb`, `status` ...) per Proxy durch; `touch_user()` (Chat-Aufmerksamkeit 120 s) und `feedback(cited)` (Rückkanal) werden in `gwt_amygdala_turn` bzw. `/api/gwt/learn` aufgerufen. Patch: `docs/72h/berichte/amythal-patches/01-mgd-gui-thalamus-gate.patch` (4 kleine Stellen, `/api/thalamus` für den Status). Test mit echtem Store/Router/Amygdala/ACC auf dem Tor: `test_amygdala_and_acc_work_unchanged_on_top_of_the_gate_as_the_gui_patch_wires_it`.
- **Image**: `02-MANIFEST-amythal.patch` (4 Python-Dateien + `/opt/mgd/lib/libamythal.so`). Die .so braucht GLIBC <= 2.34 (Gast: 2.41, `libgcc-s1` und `_ctypes` im Gast-Image vorhanden, per `debugfs` am Image gelesen).
- **Nicht angefasst** (anderen gehörend): mgd_gwt*.py, mgd-gui.py, MANIFEST, mgd_fasgwt*; die Änderungen dort sind nur als Patch abgelegt und gegen die aktuellen Dateien mit `diff -u` erzeugt.

## 4. Thalamus-Tor: Messung auf echten Signalen
Datenquelle: `amythal/collect_signals.py` liest nur lesend `GET /api/gwt/inbox?consumer=gui` (hier 98 echte Signale in ~95 min; Roh-Datei bleibt unter `/var/tmp/amythal-data`, nie in Berichten). Replay: `amythal/gate_replay.py` (`amythal/results/gate_replay.json`).
| Strom | Variante | n | Alarme verloren | Wiederholungen verworfen | Wechsel verloren |
|---|---|---|---|---|---|
| echt, NACH dem Router | pro Kanal / pro Quelle | 98 | 0 / 0 | 0 von 3 / 0 von 3 | 0 / 0 |
| modelliert VOR dem Router (Wiederholungen im Router-Takt) | pro Kanal (v1) | 1173 | **0** | 14,3 % (154 von 1078) | 1,3 % |
| modelliert VOR dem Router | pro Quelle (Standard) | 1173 | **0** | **34,0 %** (367 von 1078) | 1,3 % |
Ehrlich: auf dem echten Strom ändert das Tor nichts (der Router dedupliziert schon: `drops_since_boot unchanged 446`; der Strom hat < 1 Signal/min). Der Nutzen ist die Entlastung des Vor-Router-Stroms (modelliert, nicht gemessen) und die E-PQ-Ereignisse. Die erste Ausnahme-Regel (nur sev >= .8) verlor 2 echte Ausfall-Alarme (kanal.ausfall sev .6/.7); deshalb Veto-Kinds ab sev .5. Standard `per_source=True`, Zustand begrenzt auf 300 Quellen.

## 5. Kalibrierung (vorher/nachher, Seeds fest, Metriken in `amythal/METRIKEN.md`)
Daten: 74 handgeschriebene Alarm-Paraphrasen (nicht im Lexikon), 10 Wärme, 40 harmlose Beinahe-Treffer, 400 echte Doku-Zeilen als Negative (`docs/*.md`); 74 Gold-Signale (24 alert / 50 quiet, `amythal/data/gold_signals.json`); 83 echte Router-Signale (ohne Dubletten, 4 davon alert) als reiner Test (Regel R). Split 50/50 mit Seed 20261211, Suche (Zufall, 6000 Proben, Seed 7) nur auf Train, Bericht nur auf Test. Nachträge zur Methodik stehen ehrlich in METRIKEN.md (Aufteilung je Seite, Sicherheitsbedingung `block` bleibt `block`, `sig_t_block` fest .75).
| Seite | Metrik (Test) | v1 vorher | kalibriert | Entscheidung |
|---|---|---|---|---|
| Text | Precision / Recall / F1 / FPR | .933 / .757 / .836 / .012 | .903 / .757 / .824 / .017 | **NULL, v1 bleibt** (kein Gewinn, FPR schlechter) |
| Signal | Precision / Recall / F1 / FPR | .684 / 1.0 / .813 / .250 | **.929 / 1.0 / .963 / .042** | angenommen (F1 +.15, FPR nicht schlechter, `block` bleibt, 21 von 21) |
| Echte Signale (nur Test) | Precision / Recall / FPR | .40 / 1.0 / .076 | **.80 / 1.0 / .013** | Echtprobe nicht schlechter |
| Wiederholungsalarme (M4) | Anteil Wiederholungen noch warn/block | .219 | **.041** | besser |
| Latenz (M5) | `appraise_signal` p50 / p99 | 115 / 174 µs | 99 / 153 µs | gleich |
Kandidat: `amythal/profile.cal1.json` (kind_w, Salienz-Koeffizienten, `sig_t_note/warn`, Gewöhnung, `sig_t_block` .75, `cat_w` leer). Grenzen: nur 37 Test-Signale (13 alert) und 4 echte Alarme: die Stichprobe ist klein, der Befund "Okulus-Inhalt als Bedrohung gelesen" ist dagegen an echten Zeilen belegt. Neu kalibrieren, sobald `collect_signals.py` mehr Daten hat (ein Befehl: `run_all.sh`). Die Lexikon-Lücke bleibt: Recall auf unbekannte Formulierungen nur .58 gesamt (hostile 18/24, identity_attack 7/14, manipulation 6/13, loss_rejection 7/11, system_probe 5/12): das behebt man durch Lexikon-Ergänzung im Original (`machine-god-v1`), nicht durch Gewichte.
Kein Ergebnis-Lernsignal: `/api/gwt/calibration` steht überall auf 0 benutzt/0 unbenutzt; sobald es Daten gibt, übernimmt `lernen`/Router-Kalibrierung weiter.

## 6. Rust-Hotpath (`amythal/rs`, std only, keine Abhängigkeit)
- **Aufruf**: C-ABI als `cdylib`, geladen von `guest/opt/mgd/mgd_amythal.py` mit `ctypes` (Standardbibliothek, ohne pip). Funktionen: `amy_scan` (Lexikon-Scan + Fingerabdruck, Text- und Signal-Lexikon), `thal_new/gate/rueckkanal/habit/feedback/free` (Thalamus-Gating), `amy_table_digest` (Wache: die Bibliothek wird nur genutzt, wenn ihre generierten Tabellen denselben Digest haben wie die Python-Tabellen; sonst Python, Grund in `why()`).
- **Fallback**: `mgd_amygdala.Amygdala(native=True)` nimmt `NAT.scan`, sonst die Python-Stufe 1 (identische Zahlen). Schalter: Umgebung `MGD_AMYTHAL=0|off|aus` oder Datei `~/.machine-god/amythal/AUS`. Der Python-Code bleibt die Referenz.
- **Tabellen** werden aus den Python-Tabellen erzeugt (`amythal/gen_lex_rs.py`, `run_all.sh` bricht ab, wenn `lex.rs` veraltet ist). Rust-Quelle des Gatings = Kopie von `gating.rs` ohne serde (v1-Tests (a)-(e) laufen unverändert gegen die Kopie).
- **Parity** (`python3 amythal/parity.py`, `results/parity.json`): Original-Rust-Tests in Wegwerf-Kopie `/var/tmp/mgd-amythal-oracle` (`amythal/oracle/run_oracle.sh`): 14 Amygdala + 7 ACC + 6 Gating = 27 grün (`results/oracle-tests.txt`); Crate-Tests 6 + 4 grün (`results/crate-tests.txt`). Vergleich: Korpus 6 946 Zeilen (561 Lexikon-Phrasen allein/mit Negation/Verstärker/Großschreibung, Zufallsfolgen Seed 20261211, Umlaute, Emoji, Kontraktionen, lange Zeile): Scan Rust-nativ == Python exakt (13 892 Vergleiche in beiden Lexika), Python und nativ == Original-Rust-Amygdala (Kategorie, Urgency 1e-12, Aktion, Scores, Fingerabdruck), Gating: 40 Seeds x 300 Aufrufe, alternierend `Config::neu` und `original`, mit Rückkanal, Bursts, Overrides gegen Original-Rust (Python und nativ); ACC: 20 Seeds x 200 Ticks, alle Felder. Ergebnis: `mismatches: 0`.
- **Latenz** (`results/bench.json`, 3000 Aufrufe, µs):
| Pfad | Python p50 / p99 | nativ p50 / p99 |
|---|---|---|
| appraise_text kurz (3-12 Wörter) | 49,7 / 113,2 | 23,9 / 50,9 |
| appraise_text lang (150-250 Wörter) | 1088 / 2141 | 320 / 430 |
| nur Stufe 1 lang | 611 / 888 | 98 / 141 |
| Gate 1 Signal | 1,6 / 2,0 | 3,0 / 3,9 |
| Gate 6 Signale | 6,9 / 11,8 | 5,2 / 6,9 |
- **Bau**: `flock /var/tmp/mgd-build.lock nice -n 10 env CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR=/var/tmp/mgd-target-amythal cargo build --offline --release --manifest-path amythal/rs/Cargo.toml`; Artefakt `amythal/dist/libamythal.so` (= `guest/opt/mgd/lib/libamythal.so`), sha256 in `results/libamythal.sha256`, 451 KB, GLIBC_2.34. Nicht im Gast gestartet (kein Image-Tausch durch mich): im Gast ist der Pfad bis zur Image-Welle der Python-Fallback.
- **Nicht gebaut**: E-PQ-Update und GRID-Schritt als Rust (E-PQ rechnet im Hook-Prozess der Gefühlsschicht, nicht im GUI-Prozess; GRID gehört einem anderen Paket).

## 7. Schalter: Amygdala/Thalamus auf active (exakt, mit Vorwerten und Rückweg)
Alles im Gast als Nutzer `mg` (Verzeichnisse unter `~/.machine-god/`, HOME des GUI-Prozesses). Nichts davon habe ich gesetzt.
**Heutiger Zustand (Vorwerte sichern)**: Amygdala und ACC sind schon `active` (kein Flag = active). Vorwerte festhalten: im Gast `ls -la ~/.machine-god/amygdala ~/.machine-god/acc ~/.machine-god/thalamus ~/.machine-god/okulus ~/.machine-god/amythal 2>&1; env | grep -E 'MGD_(AMYGDALA|ACC|THALAMUS|AMYTHAL)'` und die Zähler vom Host: `curl -s 127.0.0.1:8867/api/amygdala`, `/api/acc`, `/api/thalamus`.
| Schritt | Aktion | Kill-Schalter / Rückweg |
|---|---|---|
| 1 Image-Welle | Patches 01 + 02 einspielen (Aufsicht), Dateien + `lib/libamythal.so` ins Image | Image `.vor-*` Rückweg der Welle |
| 2 Native prüfen | nach Neustart im Gast `python3 -c "import sys; sys.path.insert(0,'/opt/mgd'); import mgd_amythal as N; print(N.available(), N.why())"` muss `True loaded /opt/mgd/lib/libamythal.so` zeigen; dann `python3 /opt/mgd/test_mgd_amythal.py` | `touch ~/.machine-god/amythal/AUS` oder `MGD_AMYTHAL=0` (sofort Python) |
| 3 Thalamus-Tor Schatten | ohne Flag läuft es automatisch im SCHATTEN (zählt, verwirft nichts, feuert kein E-PQ). 6 h messen: `curl 127.0.0.1:8867/api/thalamus` | `touch ~/.machine-god/thalamus/AUS` (reiner Durchlass) |
| 3a Freigabe-Kriterium Tor (vorab festgelegt) | GO, wenn nach >= 6 h `seen` >= 200, `errors` 0, `would_drop/seen` zwischen 5 % und 60 %, in `by_kind` für `immune.unit_down`, `kanal.ausfall`, `amygdala.alarm` 0 verworfen, und die Zahl der `amygdala.alarm` pro Stunde nicht unter dem Vorwert liegt | sonst im Schatten lassen |
| 4 Thalamus-Tor active | `touch ~/.machine-god/thalamus/AKTIV` | `rm ~/.machine-god/thalamus/AKTIV` (zurück in den Schatten) oder `AUS` |
| 5 Kalibrierprofil | `cp profile.cal1.json ~/.machine-god/amygdala/profile.json` (wird innerhalb von 10 s ohne Neustart geladen, `/api/amygdala` zeigt `profile: cal1`) | `rm ~/.machine-god/amygdala/profile.json` (v1 in 10 s) |
| 6 Amygdala/ACC | bleiben `active` (nichts zu tun). Für Schatten: `touch ~/.machine-god/amygdala/SCHATTEN` bzw. `acc/SCHATTEN`; aus: `AUS`; E-PQ aus: `EPQ_AUS`; nur die neuen Signal-Ereignisse aus: `EPQ_SIGNALS_AUS` | Datei löschen / `MGD_AMYGDALA=0` hält die Schleife an |
Nach Schritt 5 messen (Beleg für PASS): `/api/amygdala` über 6 h: Dauer-WARN-Quellen `okulus.inhalt~...` deutlich unter dem Vorwert (Vorwert 16:45: 6), `alarms` für `kanal.ausfall` unverändert (die echten Ausfälle mail/wa/phone bleiben ALARM), `errors` 0.

## 8. Befehle zum Nachmessen
- Alles: `bash ~/entityos-mgd/amythal/run_all.sh` (40 s).
- Selbsttests (JSON): `cd ~/entityos-mgd/guest/opt/mgd && for t in amygdala acc okulus_thalamus thalamus_gate amythal; do python3 test_mgd_$t.py; done`.
- Parity: `~/entityos-mgd/amythal/oracle/run_oracle.sh /var/tmp/amythal-oracle-out && python3 ~/entityos-mgd/amythal/parity.py /var/tmp/amythal-oracle-out`.
- Originaltests: `cat ~/entityos-mgd/amythal/results/oracle-tests.txt`.

## 9. Offene Punkte und Grenzen (ehrlich)
- Die Bibliothek lief nur auf dem Host (glibc 2.43); der Gast (glibc 2.41) ist per Symbolversion (<= 2.34) und `debugfs` geprüft, aber nicht gestartet.
- Das Thalamus-Tor hat auf dem echten Strom nichts verworfen (Router dedupliziert vorher); der Entlastungswert 34 % gehört zu einem modellierten Vor-Router-Strom.
- Kalibrierung auf kleinen Stichproben (siehe 5). Text-Gewichte: NULL. Lexikon-Recall auf neue Formulierungen .58: Lexikon im Original-Repo erweitern.
- ACC: 3 von 7 Kanälen ohne Sensor im Gast (mood braucht AURA, coherence QR, activity Rumination): bewusst nicht erfunden.
- `hold_level` ist nur Anzeige (kein eigener Riegel); Marker lernen weiter nicht mangels Ausgangssignal (`/api/gwt/calibration` 0/0).
- Beim Messen fiel auf (nicht mein Paket): die VM wechselte laut `~/mgd/wache.log` mehrfach zwischen `ok` und `aus-gewollt` (16:52 bis 17:05); `mgd status` zeigte zeitweise `stopped`, während der Desk antwortete. Ich habe nichts davon ausgelöst.

AMY_THAL_RESULT: READY

## 10. Thalamus-Tor Neukalibrierung thal2 (12.12.2026 ~03:00; Bericht `docs/72h/berichte/thal2.md`)
**Ursache der 72 %** (Live 02:41-03:00, `/api/thalamus`): would_drop 268 von 375 = epq.mood 213 (von 242 gesehen, 88 %) + immune.unit_down 44 (von 64) + omni.backend 11 (von 16), alle anderen Kinds 0. Es sind ausschliesslich wertgleiche Wiederholungen (Stimmung unveraendert, 4 Dienste "healthy" sev 0.0, Backend "up" sev 0.2; `/api/immune`: alle gruen, kein Vorfall im Fenster). Der Router wirft dieselben ohnehin als `unchanged` weg (gleicher Hash). Kein Fehlklassifizieren der Gewichte: Rauschen.
**Folge fuer das Kriterium 3a**: "0 verworfen fuer immune.unit_down" ist wortwoertlich nie erfuellbar, solange gruene Wiederholungen (sev 0) laufen; und die Quote 5-60 % misst das Rauschverhaeltnis des Stroms, nicht die Guete des Tors. Vorschlag (neues Kriterium 3a'): Verlust MUSS = 0 (sev >= .5 der Schutz-Kinds, sev >= .8, Alarmregel R, Zustandswechsel), Alarm-Recall 1.0, Verlust GEAENDERT <= 1 %, errors 0, seen >= 200, Latenz p99 < 100 us.
**Echte Luecke gefunden und geschlossen**: ein Zustandswechsel mit gleicher Schwere (Konnektor on/off sev .2, Rueckkehr "wieder verbunden" sev .2) wurde vom gewoehnten Kanal verworfen (Test: off gain .20, on gain .16 < .25). Profil `profiles/thalamus-cal2.json`: `transition_kinds` = ein veraenderter Wert derselben Quelle bei immune.unit_down, kanal.ausfall, omni.backend, kanal.zustand, connector.changed wird nie verworfen (Grund `transition`). Gating-Konstanten/Gewichte unveraendert (Rust-Parity-Vertrag).
Lader (rueckwaertskompatibel): `Gate(profile=...)` oder Datei `~/.machine-god/thalamus/profile.json` bzw. Umgebung `MGD_THALAMUS_PROFILE`, alle 10 s per mtime neu geprueft, fehlt/kaputt = erstes Tor. Ohne Profil Zahl fuer Zahl gleich (Test). `/api/thalamus` zeigt `profile` und `by_reason`.
Metriken (eingefroren in `amythal/METRIKEN-thal2.md`, sha in `amythal/results/thal2-frozen.sha`), Replay `python3 amythal/thal2_replay.py --calm [--dense] [--profile ...]`, Holdout = zweite Zeithaelfte:
| Szenario (Holdout B) | Profil | Quote | Verlust MUSS | Alarm-Recall | Verlust GEAENDERT | Wiederholungen verworfen | Latenz p50/p99 us |
|---|---|---|---|---|---|---|---|
| ruhig (15-min-Takt) | aus | .370 | 0 | 1.0 | 0 | .654 | 3.4 / 7.4 |
| ruhig | cal2 | .370 | 0 | 1.0 | 0 | .654 | 3.5 / 9.0 |
| dicht (60-s-Takt, Quote ~Live) | aus | .820 | **2** | 1.0 | 0 | .940 | 3.4 / 9.0 |
| dicht | cal2 | .820 | **0** | 1.0 | 0 | .942 | 3.3 / 7.3 |
Parity Python == Rust (nativ) auf allen vier Laeufen: max Differenz 0.0, 0 Entscheidungsunterschiede (`amythal/thal2_parity.py`, `results/thal2-parity.json`). Tests: thalamus_gate 22 PASS (6 neu), amygdala 47, acc 17, okulus_thalamus 7, amythal 7.
**Nicht uebernommen**: Heartbeat fuer identische Wiederholungen (senkt nur die Quote kuenstlich, der Router wirft sie trotzdem als `unchanged`).
**Aktivieren (nur Aufsicht/Andreas)**: Profil: im Gast als `mg` `cp /opt/mgd/profiles/thalamus-cal2.json ~/.machine-god/thalamus/profile.json` (Rueckweg `rm`), danach 6 h Schatten messen, dann `touch ~/.machine-god/thalamus/AKTIV`. Grenzen: Replay-Kern sind 355 echte Signale vom 11.12. (5,3 h); Vor-Router-Wiederholungen und Vorfaelle sind modelliert (481 synthetische Zeilen, ausgewiesen); der Live-Strom vor dem Router wird nirgends aufgezeichnet.
