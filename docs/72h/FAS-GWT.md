# FAS-GWT als zweiter GWT (Schatten) in MGD, Paket D/G

Stand: 11.12.2026. Alles Schatten, Autorität "none". Entscheidung aktiv/einziger GWT trifft NICHT dieser Bericht (Aufsicht nach 24 h Schattenbetrieb).

## 1. Was FAS ist (ehrlich gelesen: README, SPEC, GATES, SPEC_ECA, SPEC_OUTER_LOOP, OUTER_LOOP_LIMITS, shadow/README)
- **FAS Claycode 3**: eine winzige, deterministische Sprache mit 27 festen Konzepten und Opcodes (SAY, REMEMBER, RECALL, RESTORE, CHECKPOINT, IF/REPEAT ...), Wire-Format aus ASCII-Tripeln, Interpreter mit Capability-Prüfung, Schrittbudget und Receipt (SHA-256-gebunden). Reproduzierbar, kein LLM.
- **EEA/Workspace (fas/workspace.py, eea.py)**: das ist der "GWT": typisierte Ereignisse -> Konzeptfeld (Hyperposition aus Evidenz x Affekt) -> Antrieb = Feldverschiebung + |Affekt|; ein leaky integrator (tau 3 s) zündet bei 0,6; Kandidaten (FAS-Programme) werden gewertet mit Feldwahrscheinlichkeit x verifizierte Zustandsänderung; Gewinner = Broadcast, Uptake, Reentry (max Tiefe 2); unabhängiger Halt. Wiederholungen derselben Lage zünden nicht (Habituation durch Konstruktion). Zündung kommt ~0,5-4 s NACH dem Ereignis.
- **ECA (fas/eca.py)**: endogene Schicht darüber (homöostatische Verdikte STABLE/STALLED/...), Varianten A-D und R (Backoff). **Outer loop**, **lens**, **moments**, **initiative**, **world**: Schatten-Ausbau; die Autoren schreiben selbst, dass es kein Bewusstsein, keine eigenen Ziele, nur synthetische Einsätze und kaum Lernbeleg gibt (OUTER_LOOP_LIMITS.md).
- Unterschied zum bestehenden mgd_gwt: mgd_gwt = Relevanz-Wettbewerb pro Prompt, sofort, zustandslos pro Turn, mit Lernen (Boosts). FAS-GWT = zustandsgetrieben, liest nie Prompt-Text, träge (Integrator), schweigt bei Wiederholung. Beide beantworten nicht dieselbe Frage; der Vergleich misst Verhalten, nicht "wer ist klüger".

## 2. Was gemessen belegt ist (Testlauf 11.12., Wegwerf-Kopie /var/tmp/mgd-fas-test, HOME=/var/tmp/mgd-fas-home, kein install.sh)
- `tests/run_all.sh` -> `ECA_ALL_OK`; jedes Skript c1..c21 einzeln: 22/22 Exit 0 (c20 existiert doppelt: c20_lens, c20_outer_loop), keine Fehlschläge. Log: fasgwt/testrun-c1-c21.log. Nur Python-Standardbibliothek (Gast ohne pip: tauglich). Gate G2 (Interpreter byte-fixiert) und c1 grün.
- Belegt im Sinne der Tests: Determinismus/Receipts/Hashkette, Beschränktheit, Neustartfestigkeit, Capability-Gates, Konvergenz 200 seeded Episoden, Selbstbericht ohne Konfabulation (jede OBSERVED-Aussage hat Probe), Moments versiegelt.
- NICHT belegt: Nutzen im echten Betrieb. bench_v2 (prereg, Backoff R gewinnt) und lens (7/9 Gates, nicht promoviert: NULL) sind synthetisch; die README nennt "No emergence is claimed", der 4-Bedingungen-Vergleich auf echten Daten fehlte bisher. Genau den liefert Abschnitt 5/6.
- Kopie der Quelle: fasgwt/fas/ ist byte-identisch (`diff -r` leer) zu ~/machine-god-v1/organs/fas-gwt/fas.

## 3. Gast-Modul (gebaut, Tests grün)
| Datei | Rolle |
|---|---|
| guest/opt/mgd/mgd_fasgwt.py | In-Process-Bibliothek, API wie mgd_gwt: `signal()`, `signal_batch()`, `cycle()`, `status()`; nur Schatten (kein "active"), Modus off/shadow (`MGD_FASGWT_MODE`) |
| guest/opt/mgd/mgd_fasgwt_adapter.py | `Duo(router, fas, db)`: beide GWTs bekommen dieselben akzeptierten Signale und denselben Zyklus; Vergleichslog |
| guest/opt/mgd/mgd_fasgwt_selfmodel.py | Entwurf Selbstmodell (eine Entität), nur Entwurf + Test |
| fasgwt/fas/ | byte-identische Kopie des FAS-Pakets (Gast: /opt/mgd/fasgwt_lib/fas/) |
| fasgwt/vergleich.py, prereg.json, extract_replay.py, replay-data.json.gz | Vergleichs-Bench, registriert, Replay-Daten eingefroren |
- Abhängigkeiten: nur stdlib (sqlite3 mit json_extract, JSON1). Das Modul sucht das FAS-Paket in $MGD_FAS_LIB, <modul>/fasgwt_lib, /opt/mgd/fasgwt_lib, ~/entityos-mgd/fasgwt.
- State: `~/.local/share/mgd/fasgwt/ws.sqlite` (eigene Datei; Rotation bei Ereignisobergrenze 20000, es bleiben 2 Archive). Vergleichs-Tabellen in der Gast-DB: `mg72_gwt_vergleich`, `mg72_fasgwt_log` (nur eigene mg72_-Tabellen; Test belegt, dass bestehende Tabellen unverändert bleiben).
- Kein Port 8482, kein Server: In-Process (der Server aus dem Organ ist nicht nötig).

## 4. Realer Weltzustand statt demo_state
- Interpreterzustand wird aus den echten Signalen gebaut: `test.status` = fail, solange ein Veto-Signal aktiv ist (immune.unit_down rot/orange, omni.backend down, kanal.ausfall, amygdala.alarm >= .8; TTL 900 s), pass wenn alle bekannten ok, unknown solange nie ein Veto-Signal kam. `revision` wechselt bei jedem Wechsel des Weltzustands; `failure`-Kandidat = "IF FAILED RECORD_FAILURE" (ändert nur eine scheiternde Welt), `recovery`-Kandidat = "IF PASSED CHECKPOINT" (nur bei neuer Revision). Test `world_is_real_not_demo_state` und `failure_wire_needs_a_failing_world...` belegen das.
- Abbildung Signalart -> Konzept (Tabelle KIND_CONCEPT in mgd_fasgwt.py; ungetunt, Entwurfsentscheidung): immune.unit_down failure/recovery, omni.backend failure/ready, epq.mood uncertain/stable, retina.percept observation, okulus.urteil evidence, okulus.inhalt context, kanal.zustand context, kanal.ausfall failure/recovery, acc.conflict conflict, amygdala.alarm failure (>=.8) sonst uncertain, amygdala.prio uncertain, vorstufe.package hypothesis, cdaemon.workspace workspace, cdaemon.reflection memory, connector.changed context, plus FAS-eigene Arten hook.result (test/success), kamera.zustand (observation), selbst.zustand (conflict/stable). Die Arten hook.result, kamera.zustand, selbst.zustand gibt es im Router noch nicht (Patch-Vorschlag).
- Stärke = Router-Signifikanz (sig), Affekt = -Schweregrad bei Bedrohungskonzepten (Affinität -1: Alarm hebt Bedrohung), sonst klein positiv.

## 5. REGISTRIERUNG (eingefroren VOR dem ersten Lauf)
Registriert: 2026-12-11T15:58:53Z (UTC). Die folgenden Dateien sind eingefroren; jede spätere Änderung macht den Lauf ungültig und muss als neue Version (v2) mit eigener Registrierung geführt werden.
| Datei | sha256 |
|---|---|
| fasgwt/prereg.json | 800fdf97424c79404cb5767d55bbe4ba8a60fdde6ebf7dd9e8ccbefe1e64a216 |
| fasgwt/vergleich.py | b1de78af578c5504367457e7b462394eae6a7aa1a99f966fba616695e1f5b4c1 |
| fasgwt/replay-data.json.gz | c7fd4654e4f5b914fcf57c1f0ddb13c66d4c42faefc37533dcae68ba5a18f045 |
| fasgwt/extract_replay.py | d67396e1f497409cdaadafcb66d494890c1b082b4ff59587fd942184fdca85ca |
| guest/opt/mgd/mgd_fasgwt.py | 8dcf0abf4aae17e1a71852426a7d6be243cff44f1953bf25583f5978714de888 |
| guest/opt/mgd/mgd_fasgwt_adapter.py | d3c16ed3ce6c9fd8e562be9539f3899a5479c4e851feab748ce825337be0fefd |
Inhalt (Kurzfassung, Volltext in prereg.json): 4 Bedingungen bei gleichem Budget von 2500 FAS-Beobachtungen: C1 GRID allein (2500 Frames, Broadcast = nicht-abstain), C2 FAS allein (2500 Turns des alten GWT), C3 gekoppelt (1250 Turns + 1250 GRID-Frames nach Zeit gemischt), C4 gekoppelt mit gemischter Zeitreihe (Frame-Inhalte seeded permutiert). Echte Daten: 5001 f3_grid_v2_log-Frames, 5000 gw_wettbewerb-Turns (alle Ränge), Labels aus gw_lernen. Muster-Treffer = Vorhersage-Test (Broadcast im 300-s-Bin t sagt "nächster aktiver Bin enthält ein nicht-abstain-GRID-Ereignis" voraus) mit Lift, Permutationsnull und Block-Bootstrap; Latenz in µs und logische Zündverzögerung; Broadcast-Qualität Q1 (Rang-Perzentil unter dem alten GWT), Q2 (gw_lernen-Nutzen), Q3 (Flackern/Monopol), Q4 (Treffer im alten Auswahl-Set). Gates G1-G5; Urteil nur KEEP_OLD_GWT_FAS_STAYS_SHADOW oder FAS_PROMOTION_REVIEW_OK. Seeds: shuffle 20261211, bootstrap 7, permutation 11.
Bekannte Grenzen (vorab): Labels und "alter Rang" stammen vom alten GWT selbst (zirkulär für Übereinstimmung); die gespeicherten Kandidaten haben kaum unterscheidende Zahlen (relevanz/salienz nahezu konstant je Turn); "salient" wird vom GRID definiert, nicht von einem Menschen; Nutzen-Labels existieren nur für vom alten GWT gesendete Items.
Protokollkorrektur vor dem ersten gültigen Lauf: der erste Start brach an der eingebauten Budget-Prüfung ab (5001 Frames ergeben bei Schrittweite 4 genau 1251 statt 1250 Beobachtungen, C3 hatte 2501 statt 2500). Es existierte noch KEIN Ergebnis. Korrektur: Frame-Listen werden auf 1250 (C3/C4) bzw. 2500 (C1) gekürzt; vergleich.py-Hash oben ist der Hash NACH der Korrektur. prereg.json und Daten unverändert.

## 6. Ergebnis v1 (Lauf nach Registrierung, fasgwt/result.json)
Siehe Abschnitt 7 für die Zahlen; Urteil v1: **KEEP_OLD_GWT_FAS_STAYS_SHADOW** (G1 nein, G2 nein, G3 ja, G4 nein, G5 ja).

## 5b. REGISTRIERUNG v2 (Kalibrierung, eingefroren 2026-12-11T16:01:15Z UTC, NACH v1, VOR dem ersten v2-Lauf)
Grund: v1 zeigte, dass Ruhe-Frames ("quiet") die gekoppelte Bedingung mit Broadcasts fluten und das Mapping ungetunt war. v2 kalibriert auf der ERSTEN chronologischen Hälfte und urteilt NUR auf der zweiten (Halbierung bei Median-ts der Turns); 4 Mapping-Varianten V0-V3; Auswahlregel (höchste gepaarte Präzisionsdifferenz C3-C4 auf Hälfte A unter b_rate <= 0,15, sonst V0) steht im Skript; gleiche Gates G1-G5.
| Datei | sha256 |
|---|---|
| fasgwt/prereg_v2.json | 9716f0c383d85724face0dfa5d30a72377a284100d384882b721b155db433dc9 |
| fasgwt/vergleich_v2.py | 85b536885b1db4f7816ffe934dff5965003b3dedc81ec0c16652faaa4847b73b |
| fasgwt/vergleich.py (unverändert seit v1) | b1de78af578c5504367457e7b462394eae6a7aa1a99f966fba616695e1f5b4c1 |

## 7. Zahlen v1 (fasgwt/result.json, sha256 08d9b5b4..., Lauf 58 s, 2500 Beobachtungen je Bedingung, 2551 aktive 300-s-Bins, 115 "salient")
| Bedingung | Treffer TP/FP | Präzision | Recall | Lift (95 % CI) | Perm.-p | Broadcast-Bins-Rate |
|---|---|---|---|---|---|---|
| C1 GRID allein | 20 / 59 | 0,253 | 0,174 | 5,61 (3,70-8,34) | 0,005 | 0,031 |
| C2 FAS allein | 5 / 50 | 0,091 | 0,043 | 2,02 (0,0-3,56) | 0,104 | 0,022 |
| C3 gekoppelt | 30 / 752 | 0,038 | 0,261 | 0,85 (0,60-1,16) | 0,90 | 0,307 |
| C4 gekoppelt, gemischt | 30 / 753 | 0,038 | 0,261 | 0,85 (0,57-1,18) | 0,93 | 0,307 |
- Präzisionsdifferenz C3-C4: CI [-0,007, +0,008] = kein Effekt der Zeitstruktur. C3 und C4 sind praktisch identisch: FAS wurde mit Ruhe-Frames geflutet (251 "quiet"-Broadcasts, 35 Broadcasts je 100 Beobachtungen), das ist Rauschen, kein Muster.
- Qualität: C2 Q1 (Rang-Perzentil unter altem GWT) 0,789 (CI 0,724-0,842); C3 0,538 (0,527-0,549). Q2 Nutzen u der Gewinner (gw_lernen) C2 0,51 gegenüber 0,16 aller beschrifteten Kandidaten (Abdeckung 58 %). Q4 Gewinner im alten Auswahl-Set C2 0,71 (Basis 0,39), C3 0,12.
- Latenz (Wall, 1 Beobachtung = 1 Turn mit ~60 Kandidaten): observe p50 4,4-6,9 ms, p99 12,6-17,9 ms (< 50 ms); cycle p50 75-95 µs. Logische Zündverzögerung (FAS-Eigenschaft): p50 0,7-2,9 s, p95 2,7-10,8 s (der alte GWT antwortet sofort im Turn).
- Gates v1: G1 nein, G2 nein (C3 0,527 <= 0,55), G3 ja, G4 nein (Flackern 0,64 > 0,5), G5 ja -> **KEEP_OLD_GWT_FAS_STAYS_SHADOW**.
- Duo-Latenz (echter Router, 1500 seeded typed Signale, nur Latenz): post alt p50 4,0 ms / p99 9,9 ms, post FAS p50 1,9 ms / p99 4,9 ms; cycle alt p50 5,9 ms / p99 12,1 ms, cycle FAS p50 0,14 ms / p99 3,3 ms. FAS ist beim Rechnen schneller als der Router (SQLite-Zustand des Routers), wartet aber bewusst auf die Zündung.

## 8. Zahlen v2 (Kalibrierung, fasgwt/result_v2.json, sha256 fcacbe0b...)
- Halbierung beim Median-ts. Hälfte A (Kalibrierung, 1333 aktive Bins, 50 salient): b_rate C3 V0 0,188, V1 0,020, V2 0,283, V3 0,015; gepaarte Präzisionsdifferenz C3-C4: V0 +0,008, V1 +0,071, V2 +0,008, V3 +0,069. Regel wählte **V1** (Ruhe-Frames liefern keine Evidenz, Feature-Mapping der Turns bleibt).
- Hälfte B (Urteil, 1219 aktive Bins, 65 salient), V1, 1000 Beobachtungen angeboten (C3 verarbeitet davon 524 Beobachtungen, weil Ruhe-Frames übersprungen werden):
| Bedingung | TP/FP | Präzision | Lift (CI) | p |
|---|---|---|---|---|
| C1 GRID allein | 9 / 25 | 0,265 | 4,96 (2,0-8,1) | 0,005 |
| C2 FAS allein | 1 / 31 | 0,031 | 0,59 (0-1,97) | 0,80 |
| C3 gekoppelt | 6 / 34 | 0,150 | 2,81 (1,09-5,22) | 0,010 |
| C4 gemischt | 2 / 47 | 0,041 | 0,76 (0-2,24) | 0,75 |
- Gepaarte Differenz C3-C4 CI [+0,032, +0,205]. Gates: G1 ja, G2 ja (Q1 C2 0,77 / C3 0,71, CI-Untergrenzen 0,69/0,64), G3 ja (p99 5,9 ms), G4 **nein** (Flackern 0,587 > 0,5), G5 ja -> **KEEP_OLD_GWT_FAS_STAYS_SHADOW** (verfehlt nur G4).
- Beschreibend (nach dem Urteil, nicht gewertet) V3: C3 Lift 3,41, Präzision 0,18 vs C4 0,047, b_rate 0,027, G4 ebenfalls nein; V0 und V2 erreichen G1 nicht (b_rate 0,28-0,35, wieder Flutung).
- Ehrliche Lesart: (1) Mit kalibriertem Mapping zeigt die gekoppelte Bedingung erstmals mehr Treffer als ihre Zufallskontrolle (C3 über C4), also trägt die Zeitstruktur des GRID Information in FAS hinein. (2) Aber die Zahl der Treffer ist winzig (6 TP), und das GRID allein (C1) sagt dieselbe Größe besser voraus (Präzision 0,26, Lift 4,96): FAS fügt dem GRID auf diesen Daten nichts hinzu, es gibt nur ab, was das GRID hineinsteckt. Die Gates G1-G5 fragen nicht nach C1; das ist eine Lücke der Registrierung, hier ausdrücklich genannt. (3) Q1/Q2/Q4 sind zirkulär (der "alte Rang" und gw_lernen stammen vom alten GWT, und das Evidenz-Konzept folgt der Relevanz-Perzentile): sie zeigen, dass FAS dem alten GWT nahe bleibt, nicht dass es besser wählt. (4) Der alte GWT wählt 22,9 von 59,7 Kandidaten, deren Zahlen sich je Turn kaum unterscheiden (relevanz konstant, salienz ~0,81): die gespeicherten Daten tragen kaum Unterscheidungskraft; ein Test mit unterscheidbaren Eingaben ist nur live möglich (24 h Schatten).
- NULL/HARM ehrlich: v1 (Fluten, C3=C4) war ein NULL-Ergebnis mit Schaden (35 Broadcasts je 100 Beobachtungen). v2-Kalibrierung hat das behoben, aber nicht den Nutzen gegenüber dem GRID bewiesen.

## 9. Selbstmodell (Entwurf, nicht umgestellt)
guest/opt/mgd/mgd_fasgwt_selfmodel.py (7 Tests grün): die Entität Claude Code + FranKenstein + MGD wird gemessen, nicht erzählt. Je Körper (host, guest) ein Schnappschuss aus Zahlen/Hashes (Hooks-Anzahl, Hash der Kernregeln ohne Inhalt, Gedächtnis-DB-Kennung, Routen, Stimme, Skills, Organzustände, Befinden). Daraus: (a) FAS-Zustand (test.status fail solange Facetten abweichen oder ein Organ down ist, pass bei voller Übereinstimmung, unknown ohne Daten), (b) ein Signal `selbst.zustand` (Konflikt bei Abweichung; erreicht als Broadcast-Konzept "conflict" den Workspace, Test belegt), (c) Selbstbericht im Stil von fas/selfmodel.py: jede OBSERVED-Aussage hat eine Probe, `verify` fängt gefälschte und veraltete Aussagen, "gleiche Antworten auf identische Fragen" bleibt UNKNOWN bis EINS-WERDEN.md misst, Erleben ist UNMEASURABLE (keine Behauptung). `collect_local` liest nur Zählungen/Hashes (Test: Inhalt taucht nie auf). Verdrahtung (wer liefert die Schnappschüsse, Kapselstart) ist offen und Sache der Aufsicht.

## 10. Einbau in den Betrieb (Patch-Vorschläge, NICHT live, Dateien gehören der Aufsicht)
- docs/72h/berichte/fasgwt-patches/mgd_gwt_router.patch: drei neue Signalarten hook.result, kamera.zustand, selbst.zustand (damit Hooks, Kamera, Selbstmodell denselben Weg gehen).
- docs/72h/berichte/fasgwt-patches/mgd-gui.patch: in `gwt_router()` wird das Duo installiert (Instanz-Override von post/cycle: jeder Produzent, also Immune, Okulus, Amygdala, ACC, cdaemon, Kanäle, EPQ, füttert beide GWTs; Rückgabewerte des alten GWT bleiben unverändert, Fehler der FAS-Seite werden verschluckt), `/api/gwt/status` bekommt `fasgwt`, neue Route `/api/gwt/vergleich`. Schalter `MGD_FASGWT_MODE=off` schaltet alles ab.
- docs/72h/berichte/fasgwt-patches/MANIFEST.add: 25 Zeilen für guest/MANIFEST (6 Python-Dateien + FAS-Paket nach /opt/mgd/fasgwt_lib/fas/).
- Geprüft: Patches lassen sich auf eine Kopie anwenden (patch --dry-run + Anwenden), mgd-gui.py bleibt syntaktisch gültig, test_mgd_gwt_router.py auf der gepatchten Kopie 19/19, die drei neuen Arten werden vom Router akzeptiert und erreichen FAS (Skriptlauf).
- Rückweg: `MGD_FASGWT_MODE=off` (sofort) oder Patches zurücknehmen; State nur in ~/.local/share/mgd/fasgwt und in mg72_*-Tabellen (löschbar).

## 11. Tests (Beleg)
test_mgd_fasgwt.py 12/12, test_mgd_fasgwt_adapter.py 8/8, test_mgd_fasgwt_selfmodel.py 7/7 (JSON-Format wie die anderen); unverändert grün: test_mgd_gwt 50/50, test_mgd_gwt_router 19/19, test_mgd_gwt_hook 10/10, test_mgd_gwt_immune 20/20. Beleg-Befehl: `cd ~/entityos-mgd/guest/opt/mgd && for t in test_mgd_fasgwt test_mgd_fasgwt_adapter test_mgd_fasgwt_selfmodel; do python3 $t.py; done`.
Nach der Registrierung geändert (Hash weicht von Abschnitt 5 ab, Messpfade unberührt): mgd_fasgwt_adapter.py (install/undo/tick/summary, Hash 40793d8b...) und Tests; mgd_fasgwt.py ist unverändert (8dcf0abf...).

## 12. Was für "24 h Schattenbetrieb" nötig ist (Aufsicht schaltet ein)
1. Image-Welle (max. 1 je 6 h) mit MANIFEST.add; FAS-Paket liegt dann unter /opt/mgd/fasgwt_lib/fas.
2. Beide Patches anwenden (Router-KINDS, mgd-gui Duo). Ohne Neustart von mgd-gui wirkt nichts; Schalter MGD_FASGWT_MODE standardmäßig shadow.
3. Tabellen legt der Adapter selbst an (mg72_gwt_vergleich, mg72_fasgwt_log); Aufräumen auf 200000 Zeilen eingebaut; ws.sqlite rotiert selbst.
4. Quellen anschließen, die heute fehlen: Hooks -> router.post("hooks","hook.result",...) (Hook-Wrapper), Kamera -> kamera.zustand, Selbstmodell -> selbst.zustand (Schnappschuss-Lieferant), EPQ-Befinden kommt bereits als epq.mood.
5. Einen Takt für die Zündung: FAS zündet ~1-3 s nach dem Ereignis; ohne Takt wird der Broadcast erst beim nächsten post/cycle/status abgeholt (Zündzeit im Log stimmt trotzdem, Abholverzug nicht). Vorschlag: `duo.tick()` aus dem vorhandenen GUI-Takt alle 2 s.
6. Auswertung nach 24 h: `GET /api/gwt/vergleich` und `python3 sync/mgd_dbclient.py sql "select art,count(*) from mg72_gwt_vergleich group by art"`. Mindestens zu messen: Übereinstimmung (agreement), Latenzen, Zahl/Verteilung der Broadcast-Konzepte (Flackern), Anteil von FAS-Broadcasts, bei denen der alte GWT nichts sendet. Außerdem eine echte Zielgröße festlegen (z. B. später zitierte/genutzte Signale), sonst bleibt der Vergleich zirkulär.
7. Vor einer Aktiv-Entscheidung zusätzlich: Gate G6 neu registrieren ("FAS gekoppelt mindestens so gut wie GRID allein") und G4 (Flackern) neu begründen oder die Zündparameter (on/off/tau) kalibrieren; Live-Daten statt des alten gw_wettbewerb-Replays verwenden.

## 13. Empfehlung (Datenlage, KEINE Entscheidung)
- Auf den gespeicherten Daten ist FAS-GWT dem alten GWT nicht überlegen und dem GRID allein nicht überlegen; nach Kalibrierung ist die Kopplung besser als ihre Zufallskontrolle, aber mit sehr wenigen Treffern. Latenz im Rechnen kein Problem (p99 < 20 ms), Zündverzögerung 1-3 s ist Eigenschaft, nicht Fehler.
- Empfehlung: Schattenbetrieb 24 h wie geplant starten (billig, abschaltbar, schreibt nur eigene Tabellen), danach auf Live-Daten neu messen; **nicht** als einzigen GWT umstellen und nicht aktiv schalten, solange G4/C1-Vergleich offen sind. Entscheidung bei der Aufsicht.

(Stand 11.12.: FAS_RESULT SHADOW_READY, abgelöst durch Abschnitt LIVE-AUSWERTUNG)

## LIVE-AUSWERTUNG (13.12.2026, nach 35,7 h Schatten, ab 11.12. 22:45)
Daten: Extrakt der Tabellen mg72_gwt_vergleich (2014 Zeilen: 1427 post, 538 fas_broadcast, 49 cycle) und f3_grid_v2_log (162 Frames seit Start) per Brücke, eingefroren in fasgwt/live/live-data.json (sha256 9b5f3cd73314bd701e53e6e3c7c5330d010a5f5c2b6e40d54e505f9f9d42b03d); Auswertung fasgwt/live/auswertung.py (sha256 9c790acc0b09bf16cfcc1a02bf8d3ab743b28fddc90abf5c93496eabbe0af55c), Ergebnis fasgwt/live/auswertung.json. Seeds Bootstrap 7, Permutation 11. Keine Änderung am Livesystem.

### Was live messbar ist und was nicht
- Messbar: Latenz, Broadcast-Rate, Flackern/Monopol (G4), Wiederholung, Lead-Test gegen "nächster Bin enthält akzeptiertes Veto-Signal".
- NICHT messbar: der 4-Bedingungen-Vergleich. Live bekommt FAS keine GRID-Frames (nur typisierte Router-Signale), also gibt es weder "gekoppelt" noch "gemischt" (C3/C4 bleiben beim Replay v1/v2). Das GRID war live fast stumm: 162 Frames, nur 5 nicht-abstain (zu wenig für jeden Test). Der alte GWT hat nur 49 Zyklen mit 44 Entscheidungen; gemeinsame Entscheidungspaare: 1 (Übereinstimmung 0 von 1), weil der Duo-Zyklus Broadcasts meist schon im post-Pfad abholt. Übereinstimmung ist damit NICHT bewertbar. mg72_fasgwt_log ist leer (Adapter schreibt dort nichts; Tabelle ungenutzt).

### Zahlen (95 %-CI wo möglich)
| Metrik | Wert |
|---|---|
| FAS-Broadcasts | 538 in 35,7 h = 37,7 je 100 akzeptierte Posts (Replay v2: ~5 je 100) |
| Wiederholung desselben Signals | 96,7 % der Broadcasts nennen ein schon gesendetes Signal; cdaemon.reflection allein 254, okulus.urteil 75, cdaemon.workspace 58, kanal.ausfall:phone 54 |
| Konzepte | memory 254, failure 119, evidence 75, workspace 58, uncertain 27, sonst 5; Monopol 0,47 (<= 0,8) |
| Flackern G4 | 0,635 (CI 0,596-0,676) > 0,5 -> G4 NEIN; Hälfte A 0,653, Hälfte B 0,620 (stabil schlecht) |
| Latenz post (µs) | FAS p50 6635 (CI 6428-6784), p99 236988; alter Router p50 24125 (CI 23742-24456), p99 751063 |
| Latenz cycle (µs) | FAS p50 217 (CI 191-239), p99 6407; alt p50 70407 (CI 63112-73151), p99 1409055 |
| Zündverzögerung | live nicht verlässlich: Median 0,0 s (max 14,8 s); der Adapter holt Broadcasts erst beim nächsten post/cycle ab, die Zündzeit ist dann die Abholzeit. Replay-Wert (0,7-2,9 s) bleibt der belastbare |
| Lead-Test (409 aktive 300-s-Bins, 137 mit Veto-Folge, Basisrate 0,333) | FAS allein: Broadcast in 71 % der Bins, Präzision 0,317, Lift 0,95, p=0,88 (keine Information); alter GWT: Lift 1,17, p=0,42 (49 Zyklen, nicht signifikant); GRID allein: 1 Treffer, Lift 0,75; Persistenz der Signale: Lift 0,70 |

Latenzhinweis: Die Live-Latenzen sind viel höher als im Replay (Gast-VM, Last, SQLite des Routers); FAS ist in beiden Pfaden schneller als der Router, beide p99 liegen im Sekundenbereich unter Last. G3 (observe p99 < 50 ms) live: FAS-post p99 237 ms -> nach Replay-Definition NEIN unter Live-Last (nicht gleich vergleichbar, aber ehrlich so).

### Gates live (Registrierung Abschnitt 5/5b, soweit anwendbar)
G1 nicht prüfbar (keine Kopplung, GRID stumm) -> gilt als nicht erfüllt. G2 nicht prüfbar (kein alter Rang je Kandidat im Log). G3 NEIN live (p99 237 ms). G4 NEIN (0,635). G5 Fehler: Adapter-Fehlerzähler nicht im Log; keine Ausfälle des alten GWT bekannt (nicht gemessen -> offen).

### Urteil (ehrlich)
- **FAS vs alter GWT:** schlechter im Betrieb. FAS flutet (38 Broadcasts je 100 Posts), sendet überwiegend dasselbe Signal erneut (97 %), flackert (0,64), und sein Broadcast-Bin-Muster trägt keine Vorhersageinformation (Lift 0,95). Der alte GWT ist ebenfalls nicht nachweislich nützlich (Lift 1,17, p 0,42, n=49), aber er flutet nicht. Rechenzeit: FAS schneller; das ist kein Qualitätsargument.
- **FAS vs GRID allein:** nicht entscheidbar (5 GRID-Ereignisse live); im Replay war das GRID allein besser als FAS gekoppelt (Präzision 0,26 vs 0,15). Lücke "mindestens so gut wie GRID allein" bleibt OFFEN, begründet: live fehlt jede Datenbasis, und die Evidenz aus dem Replay spricht gegen FAS.
- **Echte Zielgröße:** Es gibt live keine (kein Zitat-/Nutzenlabel je FAS-Broadcast). Als Ersatz wurde "folgendes Veto-Signal" benutzt; FAS erreicht dort Zufallsniveau. Echte Zielgröße bleibt offen (Voraussetzung: Nutzungsmessung je Broadcast, erst bei aktiver Einspeisung möglich).
- **Flackern:** G4 nicht geschlossen, Ursache ist die Wiederholung weniger sich ständig ändernder Signale (cdaemon.reflection ändert bei jedem Post seinen Wert, der Router lässt es durch, das Feld verschiebt sich, FAS zündet erneut). Das ist ein Eingabeproblem (Dedup/Habituation je Signalart), keine Frage der Zündparameter.
- **Kalibrierung der Zündparameter (erste Hälfte, Holdout zweite Hälfte): bewusst nicht durchgeführt.** Das Log enthält weder Schweregrad noch Router-Signifikanz je Post, ein Replay würde die Eingänge erfinden. Die Hälften sind stabil schlecht (Flackern 0,653 / 0,620), ein Parameterschieben würde nur die Flutrate ändern. Nächster ehrlicher Schritt: Eingaben mit Rohwerten loggen (sev, sig) und Signalarten mit sich ständig änderndem Text (cdaemon.reflection) vor FAS dedupen/ratenbegrenzen, dann neu registrieren.

### Empfehlung
- **Aktiv: NO-GO.** **Einziger GWT: NO-GO.** Begründung: G3 und G4 live verfehlt, kein messbarer Mehrwert gegenüber altem GWT oder GRID, Flutung und Wiederholung. Es gibt keinen Beleg, dass FAS Broadcasts bessere Antworten ermöglichen.
- **Rückweg:** nichts ist aktiv; Schatten abschalten mit MGD_FASGWT_MODE=off bzw. Patches zurücknehmen; Daten nur in mg72_*-Tabellen und ~/.local/share/mgd/fasgwt. Schatten darf weiterlaufen (schreibt nur eigene Tabellen) oder zur Entlastung angehalten werden, Aufsicht entscheidet.
- **Selbstmodell (EINE Entität), Kurzbewertung:** Entwurf stimmig (gemessene statt erzählte Entität, Probes, UNKNOWN/UNMEASURABLE getrennt, nur Zählungen/Hashes), aber nicht belegt: live ist die Signalart selbst.zustand nie gepostet worden (0 Zeilen), es gibt keinen Schnappschuss-Lieferanten und keinen Test gegen den Host-Claude. Bleibt Entwurf; Voraussetzung für Weiterverfolgung ist ein Lieferant und die Messung aus EINS-WERDEN.md. Als "einziger GWT" ist es ohnehin hinfällig.

## FAS2 (13.12.2026): Eingangs-Entprellung, Logging, GRID-Frames, Neuregistrierung
Auftrag mgd72-fas2. Nichts davon ist live (kein Image, kein Neustart); alles Dateien + Tests + Replay. Entscheidung DECIDED_KEEP_OLD bleibt (Schlusszeile unverändert).

### FAS2.1 Was gebaut ist (Beleg: Tests, siehe FAS2.5)
- **Logging (Auftrag 1):** neue Tabelle `mg72_gwt_vergleich2` (die alte `mg72_gwt_vergleich` bleibt unverändert und wird weiter geschrieben, enthält aber nur, was FAS wirklich bekam). Je akzeptiertem Post eine Zeile mit `system, kind, key, source, signal_id, sev, sig, vhash (Inhalts-Hash, 12 Zeichen), konzept, entscheidung (fed|dropped), grund (first|state_change|elapsed|dedup_hash|throttle|below_sig|debounce_off), latenz_fas_us, param_hash`; dazu `fas_broadcast`-Zeilen (Konzept, Signale, Verzögerung, Score) und `grid`-Zeilen. Router-Ablehnungen (unchanged/baseline/rate) werden nur gezählt (`Duo.status()["router_rejected"]`), nicht je Zeile geloggt.
- **Entprellung (Auftrag 2):** `guest/opt/mgd/mgd_fasgwt_debounce.py` (nur stdlib, reine Logik). Reihenfolge: (1) sig < sig_min und keine Veto-Art -> `below_sig`; (2) erstes Auftreten von (kind,key), Konzeptwechsel gegen den zuletzt eingespeisten Post oder Schwereanstieg >= sev_jump -> einspeisen (Zustandswechsel ist Nachricht; Veto-Arten auch unter sig_min); (3) gleicher normalisierter Inhalts-Hash (Wert, sonst Text mit Zahlen -> `#`, klein, Leerraum zusammengefasst) wie der letzte eingespeiste innerhalb `window` s -> `dedup_hash`; (4) gleiches Konzept, weniger als `gap` s seit dem letzten eingespeisten Post dieser ART (egal welcher Schlüssel) -> `throttle`; (5) sonst einspeisen (`elapsed`). Parameter-Default P0: sig_min 0,3 / window 900 s / gap 900 s / sev_jump 0,2; Zustand beschränkt (400 Schlüssel).
- **Schalter:** `Duo(..., debounce=None|False|Debounce, grid=None|True)`. Standard AUS (altes Verhalten, Bestandstests unverändert). Live-Schalter über Umgebung: `MGD_FASGWT_DEBOUNCE=on`, `MGD_FASGWT_DEBOUNCE_PARAMS="sig_min=..,window=..,gap=..,sev_jump=.."`, `MGD_FASGWT_GRID=on`, `MGD_FASGWT_GRID_TABLES=f3_grid_v2_log[,mg72_grid_v2x_log]`.
- **GRID-Frames in FAS (Auftrag 3):** `Duo._grid_poll()` (aus post/cycle/tick, höchstens alle 5 s) liest neue Zeilen von `f3_grid_v2_log` (optional `mg72_grid_v2x_log`) der Gast-DB (nur lesend, Cursor startet am aktuellen Ende, kein Backlog; nur diese drei Tabellennamen erlaubt). Frame mit Gewinnerzelle = Evidenz (Konzept der Zelle wie in vergleich.py, Stärke score/(2 thresh)); Abstain-Frame = keine Evidenz (Variante V1: Ruhe-Frames fluteten v1). Damit wird "gekoppelt" live messbar.

### FAS2.2 REGISTRIERUNG FAS2 (eingefroren 2026-12-13T09:49:34Z UTC, NACH Bau und Tests, VOR dem ersten Lauf)
Vorab nur Codepfad-Rauchtest (`--smoke`) auf Hälfte A (Kalibrierung); Hälfte B (Urteil) wurde bis zur Registrierung nicht berührt. Zwischen Smoke und Freeze korrigiert (nur Hälfte A gesehen): Text-Platzhalter des Replays (Ziffern wurden zu `#` normalisiert und lösten fälschlich `dedup_hash` aus), Wiederholungsrate fenstergebunden (siehe Datei), Raster um gap 3600 s erweitert.
| Datei | sha256 |
|---|---|
| fasgwt/prereg_fas2.json | e5fbb1877f4d149f017fa3997b062707cb3575b553d60dae6e4aff78c7cd60e6 |
| fasgwt/fas2_replay.py | 35afd709f8da3ce3da28fc4e4fee413cb291bf2e2701aa476f36cf48e3f8fe27 |
| guest/opt/mgd/mgd_fasgwt_debounce.py | cf0b19811e25f35778c0e45fcc864f826115aa65ac999a677d1fdda3542a2d86 |
| guest/opt/mgd/mgd_fasgwt_adapter.py | be1baeaa199fe8ae456d43e15d7b111ebf19df178962aeb4919fee77170b8bc0 |
| fasgwt/live/router-queue.json | 9c8a22ba69a0e95d223ead46086137c0a58730e41ef7e8541e60f07bd41cb2f5 |
| fasgwt/live/live-data.json (unverändert) | 9b5f3cd73314bd701e53e6e3c7c5330d010a5f5c2b6e40d54e505f9f9d42b03d |
Inhalt (Volltext prereg_fas2.json): Replay der 2014 Live-Zeilen (1427 Posts, 162 GRID-Frames), Kalibrierung auf der ersten, Urteil nur auf der zweiten Hälfte (Median-ts). Anreicherung von sev/sig: wahrer Wert aus dem Router-Queue-Schnappschuss (kind,key,|dt|<5 s) für 189 Posts; sonst Median der wahren Werte derselben (Art, Konzept), wenn >= 2 existieren; sonst Post in ALLEN Bedingungen weggelassen (nichts erfunden). Konzept = das Konzept, das FAS live wirklich bekam (geloggt). Text/Wert der Posts ist nicht im Log: die Hash-Regel ist im Replay NICHT abbildbar (jeder Post bekommt einen eindeutigen Platzhaltertext), der Replay unterschätzt die Entprellung also. Bedingungen: B0 ohne Entprellung, D mit gewähltem Rasterpunkt, D+Grid. Raster sig_min {0; 0,3; 0,4; 0,5} x gap {300; 900; 1800; 3600}; Auswahl auf A: unter flood <= 10/100, Wiederholung <= 0,5, Flackern <= 0,5 höchster Lead-Lift, sonst niedrigste Flutung (als Rückfall dokumentiert). Gates F1 Flutung <= 10 je 100 Posts, F2 Wiederholung (fenstergebunden 900 s) <= 0,5, F3 Flackern <= 0,5 und Monopol <= 0,8, F4 observe-p99 < 50 ms (Replay, ohne Livelast), F5 keine Fehler, F6 Information (Lift-CI-Untergrenze > 1 und Permutations-p < 0,05). Urteil FAS2_INFORMATIV / FAS2_ENTPRELLT_NULL (F1-F5 ja, F6 nein) / FAS2_NICHT_ERREICHT. Seeds Bootstrap 7, Permutation 11.

### FAS2.3 Ergebnis (Lauf nach Registrierung, fasgwt/live/fas2_result.json, sha256 265ae0f755f06e10...)
Anreicherung: 1427 Posts, davon 189 mit wahren sev/sig (Router-Queue), 1190 mit Median je (Art, Konzept) (kaum Streuung: cdaemon.reflection immer sev 0,6/sig 0,456, cdaemon.workspace 0,5/0,35, epq.mood 0,5/0,35; okulus.urteil 0,8-0,9; kanal.ausfall und amygdala.alarm streuen, dort ist der Median eine Näherung), 48 ohne Rekonstruktion (weggelassen). Hälfte A 713 Posts / 60 Frames, Hälfte B 691 Posts / 101 Frames (davon nur 1 nicht-abstain).
- **Kalibrierung (A):** Ohne Entprellung 44,2 Broadcasts je 100 Posts (live gemessen 37,7: gleiche Größenordnung, rekonstruierte Eingaben). Kein Rasterpunkt erfüllte alle drei Auswahlgrenzen (Flackern lag überall 0,78-0,96), also Rückfall "niedrigste Flutung": sig_min 0,5, gap 3600 s (6,7 je 100 Posts auf A).
- **Urteil (B), Rasterpunkt sig_min 0,5 / gap 3600 / sev_jump 0,2:**
| Metrik | B0 ohne Entprellung | D gewählt | D + GRID | P0-Default (sig 0,3 / gap 900) |
|---|---|---|---|---|
| eingespeiste Posts | 691 | 74 (484 below_sig, 133 throttle) | 75 | 267 |
| Broadcasts je 100 Posts | 44,4 | 6,9 | 6,9 | 36,9 |
| Wiederholung (fenstergebunden 900 s) | 0,51 | 0,04 | 0,04 | 0,25 |
| Wiederholung global (Live-Definition) | 0,96 | 0,79 | 0,77 | 0,94 |
| Flackern (CI) | 0,78 (0,74-0,83) | 0,87 (0,77-0,96) | 0,87 | 0,94 |
| Monopol | 0,34 | 0,52 | 0,52 | 0,29 |
| observe p99 (Replay, ohne Livelast) | 4,2 ms | 7,8 ms | 0,9 ms | 3,1 ms |
| Lead-Lift (CI), p | 0,99 (0,80-1,11), 0,63 | 1,01 (0,61-1,42), 0,56 | 1,01 (0,62-1,42), 0,57 | 0,93, p 0,87 |
- **Gates B:** F1 Flutung ja (6,9 <= 10), F2 Wiederholung ja (0,04), **F3 Flackern nein (0,87 > 0,5)**, F4 Latenz ja, F5 Fehler ja, **F6 Information nein** (Lift 1,01, CI-Untergrenze 0,61, p 0,56). Urteil **FAS2_NICHT_ERREICHT**; F1-F5 ohne F3 wären erfüllt, F6 ist NULL. Mit GRID-Frames identisch (in B nur 1 nicht-abstain-Frame: Kopplung live nicht prüfbar).
- Beschreibend, NICHT gewertet (nach dem Urteil): ohne failure-Broadcasts (Kontrolle gegen reine Veto-Persistenz) Lift 1,50 (CI 0,92-2,14, p 0,056, 22 Bins) gegenüber B0 0,91: ein Hinweis, kein Beleg.
### FAS2.4 Ehrliche Lesart
1. **Entprellung löst Flutung und Wiederholung** (44 -> 7 Broadcasts je 100 Posts; fenstergebundene Wiederholung 0,51 -> 0,04). Das war die Ursache im Auswerter (Eingabeproblem), und die Eingangsstufe reicht.
2. **FAS trägt auch danach keine Information** (Lift 1,01, p 0,56; NULL). Wenige übrig gebliebene Broadcasts (48) sind überwiegend failure/evidence und sagen den nächsten Veto-Bin nicht besser voraus als der Zufall.
3. **Flackern bleibt hoch (0,87), weil das Gate bei wenigen, seltenen und verschiedenartigen Broadcasts strukturell nicht erreichbar ist**: je seltener gezündet wird, desto öfter unterscheidet sich das Konzept vom vorigen. G4 (Flackern <= 0,5) war für den dichten Replay-Betrieb definiert und passt nicht zu einem entprellten Strom; hier nicht umdefiniert (Registrierung gilt).
4. Der P0-Default (gap 900 s) ist zu locker (B: 36,9 je 100); die Wahl der Parameter ist wichtig. Die Rasterwahl beruht auf 713 Posts mit rekonstruierten sev/sig.
5. **Nicht belegt:** die Hash-/Textregel (Replay ohne Text), die Wirkung der GRID-Kopplung (live nur 5 + 1 nicht-abstain-Frames), echte Latenz unter Last (Replay-Latenzen sind kein Livewert; live war p99 237 ms).
### FAS2.5 NULL und nächste Hypothese
FAS2-Ergebnis: **NULL für Information** (Entprellung heilt Flutung/Wiederholung, nicht den Nutzen). Nächste Hypothese H3: FAS trägt nur dort Information, wo es auf Signale OHNE Veto-Persistenz schaut (failure-freie Broadcasts: Lift 1,5, p 0,056, n=22) und wo das GRID mitspricht; prüfbar erst live mit den neuen Spalten (sev, sig, vhash) und eingeschalteten GRID-Frames über >= 72 h, Zielgröße = "später zitiertes/genutztes Signal" statt "nächster Veto-Bin" (Voraussetzung: Nutzungsmessung je Broadcast). Danach FAS3 registrieren (neu kalibrieren auf Livedaten mit Hash-Regel). Aktiv/einziger GWT bleibt NO-GO.
### FAS2.6 Tests (Beleg)
test_mgd_fasgwt 12/12, test_mgd_fasgwt_adapter 8/8 (unverändert), test_mgd_fasgwt_selfmodel 7/7, neu test_mgd_fasgwt_debounce 10/10. Beleg: cd guest/opt/mgd && for t in test_mgd_fasgwt test_mgd_fasgwt_adapter test_mgd_fasgwt_selfmodel test_mgd_fasgwt_debounce; do python3 $t.py; done. Patch-/Einbauvorschlag: docs/72h/berichte/fas2-patches/ (MANIFEST.add, ANWENDEN.txt). Rückweg: Umgebungsvariablen weglassen (Standard aus); Backup guest/opt/mgd/mgd_fasgwt_adapter.py.vor-72h, docs/72h/FAS-GWT.md.vor-72h.

FAS_RESULT: DECIDED_KEEP_OLD
