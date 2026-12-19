# LOOP: der 2-Stunden-Selbstverbesserungsloop von MGD (Paket E)

Stand 2026-12-11. Funktionale Sprache: nichts hier behauptet oder misst Bewusstsein oder Erleben. Alle Bench-Zahlen kommen aus synthetischen Stroemen (feste Seeds); ein PASS ist ein Vorschlag fuer einen Patch, kein Beleg ueber das Live-System.

## Zweck
MGD loest alle 2 Stunden SELBST (systemd-Timer in der VM, `mgd-loop.timer`, `OnUnitActiveSec=2h`) einen Zyklus aus: lesen was zuletzt gemessen wurde, eine Hypothese mit biologischem Vorbild waehlen, die kleinste Aenderung NUR im Schatten anwenden, mit festen Seeds vorher/nachher messen und nur bei bestaetigtem Gewinn einen Patch fuer die Aufsicht ablegen. NULL und HARM werden mit Zahlen festgehalten. Kein Netz ausser dem Omnipool (127.0.0.1), kein lokales Modell, Laufzeit je Zyklus < 10 min (Zeitlimit 540 s im Code; gemessen < 1 s), `MemoryMax=600M` (gemessen 25 MB RSS).

## Zyklus (Code: `guest/opt/mgd/mgd_loop.py`)
1. **Lesen**: eigene Historie (`mg72_loop`), Zaehler der Organ-Tabellen `f3_*`/`gw_*`/`mg_*` (nur lesend, `mode=ro`), `BIO_GWT_STATUS.md` (Zaehler NULL/HARM/PASS), Aktivitaet je Zielorgan fliesst in die Auswahl ein.
2. **Waehlen**: aus dem Register `loop/hypothesen.json` (Kopie im Zustand `~/.mgd/loop/hypothesen.json`): erste ungetestete Hypothese (Status offen/kandidat) nach `prio`, dann Organ-Aktivitaet, dann id. Sind alle getestet: Wiederholung der aeltesten mit neuem Seed-Block (Seeds + 100 * Laeufe). Hat der Zyklus zusaetzlich Omnipool und Schluessel, fragt er ueber `omni_picker`/`omni_llm` (Klasse reason) nach EINEM neuen Kandidaten; der Vorschlag wird gegen eine Whitelist (Schluessel + Zahlenbereiche je Adapter) und ein URL-Muster geprueft und nur als Status `kandidat`, `quelle_geprueft=false` eingereiht: er darf im Schatten gemessen werden, bekommt aber nie einen Patch (Link im Gast nicht pruefbar, das macht die Aufsicht). Sind keine offenen mehr da, bildet `combine` aus zwei angenommenen Overlays desselben Adapters eine Kombination `K...`.
3. **Schatten**: die Aenderung ist ein Parameter-Overlay (oder ein Mechanismus, der nur in `loop/mgd_loop_bench.py` lebt) und laeuft in einem Bench-Adapter, der die ECHTEN Organ-Funktionen aufruft (`mgd_okulus_thalamus.step`, `mgd_gwt.compete/apply_reward`, `mgd_eea_math.q_step`, `mgd_cdaemon.epq_update`). Live-Dateien und Modulkonstanten werden nie geschrieben; jeder Zyklus vergleicht SHA-256 der Live-Dateien und die Konstanten vorher/nachher (`live_unchanged`).
4. **Bench**: feste Seeds [0..4], vorher (Overlay leer) gegen nachher. Schwelle steht VOR dem Lauf im Register: `schwelle.main_rel` (Standard +3 % relativ, Nenner mind. `floor`), kein Waechter darf um mehr als seine Toleranz schlechter werden. Ein Waechter-Verstoss ist HARM, auch wenn die Hauptmetrik steigt.
5. **Uebernahme**: nur PASS UND PASS auf zweiten, ungesehenen Seeds (+1000, Holdout): Status `vorschlag` + Patchdatei (`patches/<id>-<ts>.json`, Kopie nach `$MGD_LOOP_PATCH_DIR` = `docs/72h/berichte/loop-patches/`). Der vorhandene Immune-Mechanismus (`mgd_gwt_immune.py`) bedient nur seine eigenen Knoepfe (`claude_min_sig` usw.), nicht diese Overlays; deshalb Patch + eigener Settle: `mgd_loop.py apply ID` schreibt `overlay_live.json` (mit Sicherung `.vor-<ts>`), misst danach nochmal (Settle-Check) und rollt bei Verschlechterung automatisch zurueck; `mgd_loop.py rollback ID` stellt die Sicherung wieder her. Ein Zyklus wendet NIE selbst an. Kein Organ liest `overlay_live.json` heute: die Verdrahtung ist Sache der Aufsicht (siehe Grenzen).
6. **Protokoll**: eine Zeile in der Tabelle `mg72_loop` (Spalten: zyklus, ts, hyp_id, verdict, main_name, before, after, rel, holdout_rel, guards, gelesen, patch, dauer_s, live_unchanged ...), ein Block `## Zyklus N — <ts>` in `~/.mgd/loop/protokoll.md` (und, wenn `MGD_LOOP_MD` gesetzt ist, in diese Datei). Die Aufsicht uebernimmt die Bloecke nach LOOP.md (`## Zyklus N`) und zaehlt die Zyklen live ueber `select count(*) from mg72_loop where modus='run'`.

## Befehle
`mgd_loop.py seed | status | once [--dry] | run [--no-propose] | apply ID | rollback ID | combine`  (`once --dry` schreibt nichts, auch keine DB; `run` = Zyklus mit Schreiben und optionalem Omnipool-Vorschlag).

## Registerliste (Startkandidaten, Quellen am 11.12.2026 per HTTP 200 / Crossref-Titel geprueft)
| id | Bio-Prinzip | Organ | Overlay | Adapter | Quelle |
|---|---|---|---|---|---|
| H01 | Habituation (Rankin 2009) | okulus_thalamus | `{"cfg": {"h_max": 0.95, "relay_z": 2.5, "tau_attack": 60}}` | thalamus | https://doi.org/10.1016/j.nlm.2008.09.012 |
| H02 | Habituation | okulus_thalamus | `{"cfg": {"tau_release": 1800}}` | thalamus | https://doi.org/10.1016/j.nlm.2008.09.012 |
| H03 | Predictive Coding (Rao & Ballard 1999) | okulus_thalamus | `{"mode": "seasonal"}` | thalamus | https://doi.org/10.1038/4580 |
| H04 | Predictive Coding + Praezisionsgewicht (Feldman & Friston 2010) | okulus_thalamus | `{"cfg": {"mad_floor": 0.02}}` | thalamus | https://doi.org/10.3389/fnhum.2010.00215 |
| H05 | Synaptische Skalierung (Turrigiano 2008) | gwt | `{"scale_target": 0.6}` | gwt | https://doi.org/10.1016/j.cell.2008.10.008 |
| H06 | Neuromodulation Locus coeruleus (Yu & Dayan 2005) | gwt | `{"surprise_gain": 1.0}` | gwt | https://doi.org/10.1016/j.neuron.2005.04.026 |
| H07 | Schlaf-Downscaling (SHY, Tononi & Cirelli 2014) | gwt | `{"decay": 1.0, "shy_every": 20, "shy_factor": 0.9}` | gwt | https://doi.org/10.1016/j.neuron.2013.12.025 |
| H08 | Complementary Learning Systems / Replay (Konsolidierung) | gwt | `{"replay_k": 2}` | gwt | https://arxiv.org/abs/2201.12604 |
| H09 | Asymmetrische LTD (schnelle Extinktion) | gwt | `{"alpha_down": 0.3}` | gwt | https://arxiv.org/abs/2012.10390 |
| H10 | Replay-Konsolidierung im Schlaf | eea | `{"mode": "replay_fit"}` | eea | https://arxiv.org/abs/2007.09560 |
| H11 | Neuromodulation | eea | `{"wts": [1, 1, 0.3]}` | eea | https://arxiv.org/abs/2411.06746 |
| H12 | Allostase | epq | `{"allo_rate": 0.3, "allo_tau": 0.01}` | epq | https://arxiv.org/abs/2109.06580 |
| H13 | Allostase, milde Dosis | epq | `{"allo_rate": 0.15, "allo_tau": 0.005}` | epq | https://arxiv.org/abs/2406.08471 |
| H14 | Metaplastizitaet | epq | `{"lr_floor": 0.05}` | epq | https://arxiv.org/abs/2002.09571 |

Recherche: Kandidatenliste zuerst ueber Free-Pool (`gen`) entworfen; die vom Free-Pool genannten arXiv-IDs waren zum grossen Teil erfunden (nicht aufgenommen). Aufgenommen sind nur Quellen, die ich per arXiv-API/Crossref gegen den Titel und per HTTP 200 geprueft habe. Zwei weitere Kandidaten-Links (ein GitHub-Repo, ein DOI) lieferten 404 und wurden gestrichen.

## Bench-Adapter (loop/mgd_loop_bench.py)
- `thalamus`: Strom sicht_neu bei dt=30 s (Ambient-Jitter, Uhr-Tick alle 20 Schritte, beschaeftigte Phasen, seltene Ereignisse, Bursts). Haupt: `event_recall` (hoeher besser). Waechter: `ambient_relay_rate` (Toleranz 0.01 absolut), `burst_recall` (0).
- `gwt`: 6 Themen, je ein guter und ein gleich relevanter Ablenker, Drift bei Zug 200, ein selten gezeigtes Thema. Haupt: `adapt_retain_acc` (Mittel aus Anpassung nach dem Drift und Behalt des seltenen Themas). Waechter: `stable_acc` (0.02).
- `eea`: Druck q (echte `q_step`) mit Zuendung per Hysterese, Vorfaelle gegen Rauschen (unlernbare Neuheit). Haupt `ignition_f1`, Waechter `recall` (0.05). `replay_fit` waehlt gamma und Neuheitsgewicht offline auf aufgezeichneten Trainings-Episoden und misst auf anderen Seeds.
- `epq`: echte `epq_update`/`lr_next`; chronische Last auf Dimension 0 (Schritte 100-300). Haupt `sensitivity_in_chronic_load` (Antwort auf Testreiz unter Dauerlast / Antwort vorher), Waechter `acute_response_pre` (0.03), `recovery_abs_P_end` (0.05).

## Protokollformat
`## Zyklus N — <ISO-Zeit>` gefolgt von: Hypothese (Art neu|wiederholung), Bio-Prinzip/Organ/Quelle, Overlay + Schwelle, Messung (Hauptmetrik vorher/nachher/relativ), je Waechter vorher/nachher/Regression/Toleranz, Holdout, Ergebnis (**PASS|PASS_UNBESTAETIGT|NULL|HARM**) mit Entscheidung, Patchname, Gelesenes, Omnipool-Vorschlag, `Live-Dateien unveraendert`, Dauer.

## Aktivierung im Gast (Aufsicht, Image-Welle)
Dateien: `guest/opt/mgd/mgd_loop.py`, `guest/opt/mgd/test_mgd_loop.py`, `loop/mgd_loop_bench.py`, `loop/hypothesen.json`, `guest/mgd-loop.service`, `guest/mgd-loop.timer`.
1. MANIFEST: die 6 Zeilen aus `docs/72h/berichte/loop-patches/MANIFEST.add` anhaengen (Tab-getrennt; `../loop/...` wird von `inject_welle.py` relativ zu `guest/` aufgeloest, `ensure_dir` legt `/opt/mgd/loop` an).
2. Link wie bei mgd-improver: in `image/inject_welle.py` den Eintrag `("/etc/systemd/system/timers.target.wants/mgd-loop.timer", "../mgd-loop.timer")` zu `LINKS` (Text in `loop-patches/inject_welle.LINKS.patch.txt`). Weitere Dateien sind nicht noetig; `mgd-gui.py` bleibt unberuehrt.
3. Nach der Welle in der VM: `python3 /opt/mgd/test_mgd_loop.py` (alle PASS erwartet), `systemctl status mgd-loop.timer` (naechster Lauf in 15 min nach Boot, dann alle 2 h), `python3 /opt/mgd/mgd_loop.py status`. Zustand liegt unter `/home/mg/.mgd/loop/`, DB-Tabelle `mg72_loop` entsteht beim ersten Lauf in der Gast-unified.db.
4. Omnipool-Vorschlaege laufen nur, wenn `/home/mg/.secret/omni.key` existiert (Schluessel wird nur vom bestehenden `mgd_gwt_immune.omni_llm` gelesen, nie von `mgd_loop.py`). Der Dienst erlaubt AF_INET nur fuer localhost (`IPAddressDeny=any`, `IPAddressAllow=localhost`); mgd-improver hat nur AF_UNIX, weil es kein Modell ruft.
5. Rueckweg: `systemctl disable --now mgd-loop.timer` (Zustand bleibt), oder die Welle ohne die 6 Zeilen.

## Grenzen (ehrlich)
- Streams sind synthetisch; die Bench-Zahlen beweisen nichts ueber Live-Verhalten. H10 (Replay-Fit, F1 0.50 -> 1.00) ist besonders optimistisch: Trainings- und Testseeds stammen aus demselben Generator.
- Der Loop aendert kein Organ. Overlay-Parameter gelangen erst in ein Organ, wenn dieses `overlay_live.json` liest oder die Aufsicht den Patch einbaut; Mechanismen mit Code (Skalierung, Replay, Allostase, saisonales Residuum) brauchen eine Code-Aenderung im Organ.
- `ambient_relay_rate` der Thalamus-Basis ist schon ~0.3 %: der gemessene Spielraum liegt beim Ereignis-Recall.

## Protokoll
## Zyklus 1 — 2026-12-11T17:00:31

- Hypothese: H01 (neu): Kanal sicht_neu: relay_z 3.0->2.5, h_max 0.9->0.95, tau_attack 120->60
- Bio-Prinzip: Habituation (Rankin 2009): staerkere Adaptation erlaubt niedrigere Relay-Schwelle; Organ: okulus_thalamus; Quelle: https://doi.org/10.1016/j.nlm.2008.09.012
- Overlay (Schatten): `{"cfg": {"h_max": 0.95, "relay_z": 2.5, "tau_attack": 60}}`; Schwelle: main >= +3 %
- Messung event_recall (Seeds [0, 1, 2, 3, 4]): vorher 0.833333, nachher 0.979167, relativ +17.5 %
  - Waechter ambient_relay_rate: 0.002827 -> 0.005655 (Regression +0.0028, Toleranz 0.01)
  - Waechter burst_recall: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.0)
- Holdout (Seeds +1000): relativ +6.4 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H01-20261211-170031.json
- Gelesen: {"tabellen": 0, "verlauf": 0, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.03 s

## Zyklus 2 — 2026-12-11T17:00:31

- Hypothese: H05 (neu): Boost-Normalisierung je Wort, scale_target 0.6 (neuer Code in learn)
- Bio-Prinzip: Synaptische Skalierung (Turrigiano 2008): Summe der Gewichte je Wort ueber Kandidaten bleibt <= Ziel; Organ: gwt; Quelle: https://doi.org/10.1016/j.cell.2008.10.008
- Overlay (Schatten): `{"scale_target": 0.6}`; Schwelle: main >= +3 %
- Messung adapt_retain_acc (Seeds [0, 1, 2, 3, 4]): vorher 0.967222, nachher 0.972778, relativ +0.6 %
  - Waechter stable_acc: 1.0 -> 1.0 (Regression +0.0000, Toleranz 0.02)
- Ergebnis: **NULL**; NULL -> getestet, nichts uebernommen
- Gelesen: {"tabellen": 0, "verlauf": 1, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.27 s

## Zyklus 3 — 2026-12-11T17:00:31

- Hypothese: H10 (neu): gamma und Neuheitsgewicht per Replay auf Trainings-Episoden waehlen, auf anderen Seeds messen
- Bio-Prinzip: Replay-Konsolidierung im Schlaf: Offline-Fit auf aufgezeichneten Episoden (Overfitted Brain); Organ: eea; Quelle: https://arxiv.org/abs/2007.09560
- Overlay (Schatten): `{"mode": "replay_fit"}`; Schwelle: main >= +3 %
- Messung ignition_f1 (Seeds [0, 1, 2, 3, 4]): vorher 0.498333, nachher 1.0, relativ +100.7 %
  - Waechter recall: 0.533333 -> 1.0 (Regression -0.4667, Toleranz 0.05)
- Holdout (Seeds +1000): relativ +125.8 % -> PASS
- Ergebnis: **PASS**; vorschlag (bestaetigt auf Holdout)
- Patch fuer die Aufsicht: H10-20261211-170031.json
- Gelesen: {"tabellen": 0, "verlauf": 2, "status_doc": {"null": 5, "harm": 3, "pass": 7}}; Omnipool-Vorschlag: skipped; Live-Dateien unveraendert: True; Dauer 0.05 s

(weitere Zyklen: die Aufsicht haengt hier die Bloecke an; Host-Probelauf mit 24 Zyklen auf Kopien: `loop/probe/protokoll-voll-24.md`)

LOOP_RESULT: READY

## LOOP2 (Stand 2026-12-12): Overlay-Leseschicht und Mechanismen mit Code
Neu: `guest/opt/mgd/mgd_overlay_live.py` (get(organ,key,default); Cache 30 s; Kill-Datei `~/.machine-god/loop/OVERLAY_AUS` oder `$MGD_OVERLAY_KILL`; Wertegrenzen je Schluessel `BOUNDS`, ausserhalb = ignoriert, nie geclippt; `rollback()` stellt `overlay_live.json.vor-*` wieder her; `override()` nur im Speicher fuer Tests/Bench). Datei: `overlay_live.json` = `{adapter: {key: wert}}`, geschrieben nur von `mgd_loop.py apply`.
Angebunden (Standard = unveraendertes Verhalten, 50/19/14/7/6 Bestandstests gwt/router/eea/bio_habit/bio_wiring weiter gruen): `mgd_gwt.apply_reward/apply_credit` (alpha_up, alpha_down, scale_target = synaptische Skalierung je Wort), `mgd_eea.py` (novel_gain, pc_rate/pc_floor; gespeichertes `p_novel` ist das gewichtete, Replay bleibt exakt), `mgd_bio_habit.Habituation` (hab_a, hab_tau). Router: nicht angebunden (seine Konstanten sind Importzeit-Werte, kein Nutzen). Neue Hilfsmodule: `mgd_eea_pc.py`, `mgd_eea_replay.py`, `mgd_epq_allo.py`. Patch-Dateien (fremde Organe): `berichte/loop2-patches/cdaemon_allo.patch.txt`, `thalamus_habit.patch.txt`.

Hypothesen (vorab festgelegt, Schwelle +3 % relativ, Seeds 0-4, Holdout +1000, Werte NICHT nachtraeglich getunt):
| id | Mechanismus | Adapter | Overlay | Hauptmetrik vorher -> nachher | Holdout | Ergebnis |
|---|---|---|---|---|---|---|
| H15 | Synaptische Skalierung (Turrigiano 2008), echter Organ-Code | gwt_live | `{"scale_target": 1.0}` | adapt_retain_acc 0.9672 -> 0.9672 (+0.0 %) | - | **NULL** (Deckel 1.0 wird nie erreicht) |
| H16 | Replay-Konsolidierung mit Validierungs-Gate | eea_replay | `{"replay_n": 6}` | ignition_f1 0.4983 -> 0.8836 (+77.3 %) | +109.3 % | **PASS** (Waechter recall 0.53 -> 0.80) |
| H17 | Predictive-Coding-Residuum als Neuheitsgewicht | eea_pc | `{"pc_rate": 0.5}` | ignition_f1 0.0844 -> 0.4138 (+329 %) | +322.5 % | **PASS** (recall 0.07 -> 0.47) |
| H18 | Allostase, beschraenkter Sollwert | epq_allo | `{"allo_rate":0.2,"allo_tau":0.01,"allo_max":0.5}` | sensitivity 0.0 -> 0.352 | - | **HARM** (acute_response_pre 0.291 -> 0.233, Toleranz 0.03) |
| H19 | Habituation mit Erholung auf dem Uhr-Tick | thal_habit | `{"hab_a":0.35,"hab_tau":1800}` | event_recall 0.8333 -> 0.9167 (+10.0 %) | +4.3 % | **PASS** (Waechter unveraendert/besser) |
Zusatzbefund H15: Sweep scale_target 0.3/0.6/1.0/1.5 -> 0.986/0.973/0.967/0.967; `gwt_live` (echter Code) == altes Schatten-`gwt` (0.972778 bei 0.6): der Organ-Code tut dasselbe wie das Bench-Modell.
Grenzen: synthetische Stroeme; H16/H17 optimistisch (Strom enthaelt unlernbare bzw. periodische Ablenker, die genau diese Mechanismen herausrechnen); H16 liefert ein `novel_gain` (hier 0.0 = Neuheit ignorieren), das als Patch-Vorschlag gilt, nicht als Live-Beleg. H18 ist ein HARM-Beleg: Ausschlag unter Dauerlast steigt, der akute Ausschlag sinkt zu stark. Probe auf Kopien: 24 Zyklen, alle `live_unchanged=1` (`loop/probe/protokoll-loop2-24.md`).

## Aktivierung LOOP2 (nach der naechsten Welle)
1. MANIFEST: Zeilen aus `docs/72h/berichte/loop2-patches/MANIFEST.add` anhaengen (ersetzt die Zeilen fuer mgd_loop.py, loop_bench, hypothesen.json durch die neuen Dateien).
2. In der VM: `python3 -m pytest /opt/mgd/test_mgd_overlay_live.py /opt/mgd/test_mgd_gwt.py /opt/mgd/test_mgd_eea.py /opt/mgd/test_mgd_bio_habit.py` und `python3 /opt/mgd/test_mgd_loop.py`.
3. Der laufende Loop zieht die neuen Hypothesen selbst (`seed` ergaenzt fehlende Register-Eintraege, bestehende Ergebnisse bleiben).
4. Ein Overlay wirkt erst nach `mgd_loop.py apply ID` (Sicherung + Settle-Check). Sofort aus: `python3 /opt/mgd/mgd_overlay_live.py off` (Kill-Datei), wieder an: `... on`, Zurueck auf Sicherung: `... rollback`. Das Gast-Overlay liegt unter `/home/mg/.mgd/loop/overlay_live.json`; Organe lesen es mit 30 s Verzoegerung.

## LOOP3 (Stand 2026-12-12): 13 Forschungskandidaten testbar gemacht, 24-Zyklen-Probelauf
Neu: Bench-Adapter in `loop/mgd_loop_bench.py` (reiner Schatten, keine Organdatei beruehrt): `gwt3` (gwt-Strom + ema_slow/ema_mix = CLS-Langsamspeicher H20, replay_every H21, meta_beta H24, surprise_decay H25, ignite_beta/ignite_theta H32; zusaetzliche Waechter adapt_early_acc, replay_ops_per_turn, false_broadcast_rate, boost_std, memory_breadth), `thal3` (CUSUM H29, adaptive Schwelle H31; Waechter relay_z_std), `thal_multi` (3 Kanaele, gemeinsame Schwallphasen, divisive Normalisierung H28), `thal_dt` (dt-Bloecke 1/30/60/600 s, H30). `_gwt_run` ist erweitert; ohne die neuen Schluessel bleibt es bit-identisch (Test: gwt 0.967222 / 0.972778, thalamus 0.833333). Schluessel + Grenzen: `SPEC` in `mgd_loop.py` (Adapter gwt3, thal3, thal_multi, thal_dt) und `BOUNDS`/`ORGAN_ADAPTERS` in `mgd_overlay_live.py` (identische Bereiche; kein Organ liest diese Schluessel heute, sie sind fuer eine spaetere Verdrahtung reserviert). Register `loop/hypothesen.json`: 19 -> 32 Eintraege, alle neuen `offen`, Quelle-URL unveraendert, `prio` nach Erwartungsnutzen (H30 0.1, H21 0.2, H28 0.3, H29 0.4, H31 0.5, danach H27, H22, H26, H23, H20, H25, H24, H32). Overlay-Werte stammen vorab aus der Forschungsdatei und wurden NICHT nach dem Lauf angepasst; Schwelle +3 % relativ, Seeds 0-4, Holdout +1000, Waechter mit Toleranz im Adapter.
Nicht aufgenommen: H33 (Messprotokoll fuer Paket D, kein Parameter, kein PASS/NULL/HARM), H34/H35 (Rust-UI, kein Bench).
Probelauf: Host-Kopien, Zustand `loop/probe/state-loop3`, DB `loop/probe/loop3.db`, `python3 guest/opt/mgd/mgd_loop.py run --no-propose` x 24 (nice 10), Protokoll `loop/probe/protokoll-loop3-24.md`. Alle 24 Zyklen `live_unchanged=1`, je Zyklus < 0.3 s.

| id | Mechanismus | Adapter | Overlay | Hauptmetrik vorher -> nachher | Holdout | Ergebnis |
|---|---|---|---|---|---|---|
| H30 | Wanduhr- statt Stichprobenzeit (dt-Stufen 1/30/60/600 s) | thal_dt | `{"mode":"dt_aware"}` | event_recall_mean_over_dt 0.8344 -> 0.7892 (-5.4 %) | - | **HARM** (ambient_relay_rate_max_dt 0.0057 -> 0.0746 bei dt=1 s, burst_recall 1.0 -> 0.93) |
| H21 | Replay nur nach Lernblock (6 je 100 Zuege) | gwt3 | `{"replay_k":6,"replay_every":100}` | adapt_retain_acc 0.9672 -> 0.9661 (-0.1 %) | - | **NULL** (Rechenlast 0.06 Replays/Zug; Vergleich: Replay 6 jeden Zug 0.9328, H08-artig 2 jeden Zug 0.9444, also besser als Dauer-Replay, aber nicht besser als gar keiner) |
| H28 | Divisive Normalisierung ueber Kanaele | thal_multi | `{"mode":"divnorm","sigma":0.1}` | event_recall 0.8511 -> 0.8298 (-2.5 %) | - | **NULL** (Ambient-Rate 0.0195 -> 0.0144 besser, Recall etwas schlechter) |
| H29 | CUSUM statt Einzelschwelle | thal3 | `{"mode":"cusum","k":0.5,"h":4.0}` | event_recall 0.8333 -> 0.6667 (-20.0 %) | - | **HARM** (ambient_relay_rate 0.0028 -> 0.0317) |
| H31 | Adaptive Schwelle (Ziel-Quote 1 %) | thal3 | `{"mode":"ath","target_rate":0.01,"window":240}` | event_recall 0.8333 -> 0.5417 (-35.0 %) | - | **HARM** (relay_z_std 0 -> 1.05, Toleranz 0.5; Schwelle schwingt, Quote zaehlt echte Ereignisse mit) |
| H27 | Predictive-Coding-Residuum mit Praezisionsboden | eea_pc | `{"pc_rate":0.3,"pc_floor":0.1}` | ignition_f1 0.0844 -> 0.3794 (+294.9 %) | +226.7 % | **PASS** (recall 0.07 -> 0.40; Stromdesign mit periodischem Ablenker: optimistisch) |
| H22 | Replay-Konsolidierung, replay_n 12 | eea_replay | `{"replay_n":12}` | ignition_f1 0.4983 -> 0.8836 (+77.3 %) | +109.3 % | **PASS** (identisch zu H16 mit replay_n 6: mehr Episoden aendern das Fit-Ergebnis nicht; Brier-Score nicht gebaut, EEA hat keine Wahrscheinlichkeit) |
| H26 | Allostase/HRRL (Sollwert gleitet, gedeckelt) | epq_allo | `{"allo_rate":0.1,"allo_tau":0.02,"allo_max":0.3}` | sensitivity 0.0 -> 0.160 (+80.0 %, Nenner = floor) | +70.1 % ist HARM | **PASS_UNBESTAETIGT** (Hauptmetrik hoch; auf Holdout verletzt ein Waechter; "Zeit im Sollbereich" nicht gebaut) |
| H23 | SHY sanfter (alle 50 Zuege 0.95) | gwt3 | `{"shy_every":50,"shy_factor":0.95,"shy_floor":0.02}` | adapt_retain_acc 0.9672 -> 0.9232 (-4.6 %) | - | **HARM** (Hauptmetrik schlechter) |
| H20 | CLS-Langsamspeicher (EMA 0.99, Mix 0.5) | gwt3 | `{"ema_slow":0.99,"ema_mix":0.5}` | 0.9672 -> 0.9672 (0.0 %) | - | **NULL** (identisch; der Langsamspeicher erreicht den Schnellspeicher nie) |
| H25 | Ueberraschungssignal mit Abklingen | gwt3 | `{"surprise_gain":2.0,"surprise_decay":0.9}` | 0.9672 -> 0.9833 (+1.7 %) | - | **NULL** (unter der Schwelle +3 %; adapt_early_acc +0.10) |
| H24 | Metaplastizitaet (Lernrate sinkt mit Nutzung) | gwt3 | `{"meta_beta":0.5}` | 0.9672 -> 0.9278 (-4.1 %) | - | **HARM** (adapt_early_acc 0.80 -> 0.57, false_broadcast_rate 0.0375 -> 0.073) |
| H32 | Ignition (Sigmoid beta 8, theta 0.5) | gwt3 | `{"ignite_beta":8,"ignite_theta":0.5}` | 0.9672 -> 0.9672 (0.0 %) | - | **NULL** (Gewinnerwerte liegen immer ueber theta: nichts wird unterdrueckt; Stellschraube waere theta, vorab nicht getunt) |
Zaehlung der 13: 2 PASS (H27, H22), 1 PASS_UNBESTAETIGT (H26), 5 NULL (H21, H28, H20, H25, H32), 5 HARM (H30, H29, H31, H23, H24).
Grenzen: synthetische Stroeme; H27/H22 sind optimistisch (Strom enthaelt genau die Stoerungen, die der Mechanismus herausrechnet; H22 == H16). H30 misst eine Fehlerklasse (Zerfall pro Aufruf gegen echtes dt) mit unkorrelierten Stichproben: der Live-Thalamus (`schritt`) nimmt dt schon aus `jetzt`; das HARM zeigt vor allem, dass der Baseline-Kaltstart bei dt=1 s traege ist (siehe loop3-patches/README.txt). H29 (CUSUM) und H31 (ATH) wurden mit den vorab fixierten Werten gemessen; ein anderer Wert (kleineres h, anderes Ziel) ist eine neue Hypothese. Kein Thalamus-Patch, weil kein Thalamus-Kandidat besteht. Patchdateien (EEA, Aufsicht entscheidet): `berichte/loop3-patches/H27-*.json`, `H22-*.json`.

## Aktivierung LOOP3 (nach der naechsten Welle)
1. MANIFEST: `docs/72h/berichte/loop3-patches/MANIFEST.add` (6 Zeilen; ersetzt die LOOP2-Zeilen derselben Ziele).
2. In der VM: `python3 /opt/mgd/test_mgd_loop.py` (28 PASS) und `python3 /opt/mgd/test_mgd_overlay_live.py` (21 PASS). Der laufende Loop zieht die 13 neuen Hypothesen selbst (`seed` ergaenzt); sie haben Vorrang durch `prio` < 1.
3. Rueckweg: Dateien aus `*.vor-loop3` zurueckkopieren oder die Welle ohne die 6 Zeilen.

## LOOP4 (Stand 2026-12-13): 6 bio-inspirierte Kandidaten aus der ChatGPT-Forschung (c), 24-Zyklen-Probelauf
Quelle der Kandidaten: `docs/72h/FORSCHUNG.md` Abschnitt "ChatGPT-Forschung (c)" (ChatGPT-Entwuerfe, Vorschlaege). Neu: Bench-Adapter in `loop/mgd_loop_bench.py` (reiner Schatten, keine Organdatei beruehrt; Thalamus-Code nur gelesen): `eea_prio` (H36), `eea_cls` (H37), `assoc_bcm` (H38), `gwt_ne` (H39), `gwt_rpe` (H40), `thal_dishab` (H41). Overlay-Schluessel mit Wertegrenzen in `BOUNDS` (`mgd_overlay_live.py`) und `SPEC` (`mgd_loop.py`, Bereiche identisch, Test): `prio_alpha`/`prio_mix`, `cls_rate`/`cls_mix` (eea), `bcm_eta`/`bcm_rate`, `ne_gain`/`ne_explore`, `rpe_lr`/`rpe_v` (gwt), `dishab_restore` (thalamus). Noch liest KEIN Organ diese Schluessel: sie gelten nur im Bench, bis ein Organ-Patch sie verdrahtet.
Die Basiswerte der 13 alten Adapter sind bit-identisch (Test `test_loop4_old_adapters_bit_identical`: SHA-256 ueber 52 Laeufe vor/nach); `gwt_ne`/`gwt_rpe` ohne Overlay == Adapter `gwt` (0.967222).
Quellen (alle per Crossref-/arXiv-API gegen den Titel geprueft; doi.org selbst antwortet fuer Psychol. Rev./Science/J. Neurosci. mit HTTP 403 durch Bot-Sperre, die Titel sind ueber die Crossref-API belegt): H36 arXiv 1511.05952 (HTTP 200, "Prioritized Experience Replay"; Singer & Frank 2009: 10.1016/j.neuron.2009.11.016, HTTP 200); H37 10.1037/0033-295X.102.3.419 (Crossref-Titel, 403); H38 10.1016/s0166-2236(96)80018-x (HTTP 200, Abraham & Bear 1996; BCM 1982 = 10.1523/JNEUROSCI.02-01-00032.1982 nur Crossref); H39 10.1016/j.neuron.2005.04.026 (HTTP 200); H40 10.1126/science.275.5306.1593 (Crossref-Titel, 403); H41 10.1016/j.nlm.2008.09.012 (HTTP 200). Ein erster Entwurf mit falscher DOI fuer Singer & Frank (lieferte einen anderen Artikel) wurde gestrichen.
Probelauf: Host-Kopien, Zustand `loop/probe/state-loop4`, DB `loop/probe/loop4.db`, `python3 guest/opt/mgd/mgd_loop.py run --no-propose` x 24 (nice 10), Protokoll `loop/probe/protokoll-loop4-24.md`. Alle 24 Zyklen `live_unchanged=1`, Exit 0, Hash der 6 Organdateien vorher == nachher. Schwelle laut Auftrag +3 % rel., Seeds 0-4, Holdout +1000, Overlay vorab fixiert (nicht getunt). Die strengeren Forschungs-Schwellen sind unten je Zeile genannt.

| id | Mechanismus | Adapter | Overlay | Hauptmetrik vorher -> nachher | Holdout | Ergebnis |
|---|---|---|---|---|---|---|
| H36 | Priorisiertes Replay (p ~ \|Fehler\|^0.6, 20 % gleichverteilt, Budget 4/Schritt) | eea_prio | `{"prio_alpha":0.6,"prio_mix":0.2}` | replay_abs_err 0.2921 -> 0.2707 (+7.3 %, Forschungsschwelle 5 % erreicht) | +10.7 % | **PASS** (Waechter Retention Phase 1 0.362 -> 0.337, besser) |
| H37 | CLS-Langsamspeicher (slow += 0.02*(fast-slow), Auslesen 50/50) | eea_cls | `{"cls_rate":0.02,"cls_mix":0.5}` | forgetting_err_A 2.365 -> 1.390 (+41.2 %, Forschungsschwelle 10 % erreicht) | - | **HARM** (Waechter relearn_err_B 0.041 -> 0.168, Toleranz 0.02: der Langsamspeicher traegt das Alte, verfehlt das Neue) |
| H38 | BCM-Metaplastizitaet (theta gleitet mit y^2) | assoc_bcm | `{"bcm_eta":0.05,"bcm_rate":0.05}` | assoc_abs_err 0.2599 -> 0.1566 (+39.8 %) | +39.1 % | **PASS** (Diversitaet 1.0 -> 1.0) |
| H39 | Noradrenerge Unsicherheit als Lernraten-Gain + Exploration | gwt_ne | `{"ne_gain":1.5,"ne_explore":0.1}` | adapt_retain_acc 0.9672 -> 0.9761 (+0.9 %) | - | **NULL** (unter +3 %; adapt_early_acc 0.803 -> 0.857; Exploration 0 -> 0.65 %, innerhalb 1 Punkt) |
| H40 | Signierter RPE (boost += lr*(r - V_Thema)) | gwt_rpe | `{"rpe_lr":0.3,"rpe_v":0.1}` | adapt_retain_acc 0.9672 -> 0.9606 (-0.7 %) | - | **NULL** (adapt_early_acc 0.803 -> 0.763, innerhalb Toleranz) |
| H41 | Dishabituation nach weitergeleitetem Ereignis (adapt *= 0.5) | thal_dishab | `{"dishab_restore":0.5}` | event_recall 0.4821 -> 0.5446 (+13.0 %) | +18.6 % | **PASS** (Ambient-Rate 0.0014 -> 0.0017, Burst-Recall 1.0) |
Zaehlung der 6: 3 PASS (H36, H38, H41), 2 NULL (H39, H40), 1 HARM (H37).
Grenzen (ehrlich): synthetische Stroeme, jeder Adapter ist ein kleines Schattenmodell, kein Organ-Code (EEA hat weder Fehlerpuffer noch Langsamspeicher; im GWT gibt es kein Symbol `context_uncertainty`, hier = Fehler-EMA). H41-Strom enthaelt absichtlich Folgeereignisse (optimistisch); der Live-Thalamus setzt `adapt` bei einem Burst schon auf 0, neu ist nur die Teilrueckstellung nach einem normalen Relay. H38: die erste Basis (abgesaettigte Hebb-Regel) war ein Strohmann und wurde VOR dem Overlay-Lauf durch eine Oja-artige begrenzte Regel ersetzt; der Gewinn gilt nur gegen diese Basis. H37: relativer Fehler > 1 heisst, dass der Schnellspeicher nach dem Wechsel auf B voellig bei A daneben liegt. H39 bleibt unter der Schwelle, mit `ne_gain` allein waere der Wert +1.1 % (nicht weiter getunt). PASS = Vorschlag, kein Live-Beleg.

## Aktivierung LOOP4 (nach der naechsten Welle)
1. MANIFEST: `docs/72h/berichte/loop4-patches/MANIFEST.add` (5 Zeilen; ersetzt die LOOP3-Zeilen derselben Ziele).
2. In der VM: `python3 /opt/mgd/test_mgd_loop.py`, `python3 /opt/mgd/test_mgd_overlay_live.py` (3 neue Tests `test_loop4_*`). Der Loop zieht H36-H41 selbst (`seed`), Vorrang durch `prio` 0.70-0.75.
3. Rueckweg: Dateien aus `*.vor-loop4` zurueckkopieren oder die Welle ohne die 5 Zeilen.


# LIVE-PROTOKOLL im Gast (mg72_loop, Export 15.12. 00:40, 39 Zyklen, 11.12. 23:00 bis 14.12. 23:05 lokal, Takt 2 h)
Quelle: python3 sync/mgd_dbclient.py sql "select zyklus,ts_iso,hyp_id,verdict from mg72_loop"; Zeiten UTC. Kein Gewinn wurde mit apply live übernommen (alle PASS auf synthetischen Strömen = nur Vorschläge). P002-P008 sind von MGD selbst über den Omnipool vorgeschlagene Kandidaten.

## Zyklus 1 — 2026-12-11T22:00:38
- Hypothese H05: NULL

## Zyklus 2 — 2026-12-12T00:01:09
- Hypothese H10: PASS

## Zyklus 3 — 2026-12-12T02:01:43
- Hypothese H12: HARM

## Zyklus 4 — 2026-12-12T03:57:25
- Hypothese H30: HARM

## Zyklus 5 — 2026-12-12T04:27:33
- Hypothese H21: NULL

## Zyklus 6 — 2026-12-12T06:27:54
- Hypothese H28: NULL

## Zyklus 7 — 2026-12-12T08:28:07
- Hypothese H29: HARM

## Zyklus 8 — 2026-12-12T10:02:33
- Hypothese H31: HARM

## Zyklus 9 — 2026-12-12T12:03:24
- Hypothese H27: PASS

## Zyklus 10 — 2026-12-12T14:04:16
- Hypothese H22: PASS

## Zyklus 11 — 2026-12-12T16:05:07
- Hypothese H26: PASS

## Zyklus 12 — 2026-12-12T18:05:37
- Hypothese H23: HARM

## Zyklus 13 — 2026-12-12T20:06:04
- Hypothese H20: NULL

## Zyklus 14 — 2026-12-12T22:06:41
- Hypothese H25: NULL

## Zyklus 15 — 2026-12-13T00:07:02
- Hypothese H24: HARM

## Zyklus 16 — 2026-12-13T02:08:06
- Hypothese H32: NULL

## Zyklus 17 — 2026-12-13T04:08:18
- Hypothese H15: NULL

## Zyklus 18 — 2026-12-13T06:09:07
- Hypothese H01: PASS

## Zyklus 19 — 2026-12-13T08:10:03
- Hypothese H06: NULL

## Zyklus 20 — 2026-12-13T08:57:26
- Hypothese H11: PASS

## Zyklus 21 — 2026-12-13T10:57:56
- Hypothese H13: HARM

## Zyklus 22 — 2026-12-13T12:16:43
- Hypothese H16: PASS

## Zyklus 23 — 2026-12-13T14:17:41
- Hypothese H02: HARM

## Zyklus 24 — 2026-12-13T16:18:49
- Hypothese H07: NULL

## Zyklus 25 — 2026-12-13T18:19:10
- Hypothese H14: NULL

## Zyklus 26 — 2026-12-13T20:19:49
- Hypothese H17: PASS

## Zyklus 27 — 2026-12-13T22:20:42
- Hypothese H03: HARM

## Zyklus 28 — 2026-12-14T00:20:42
- Hypothese H08: NULL

## Zyklus 29 — 2026-12-14T02:21:15
- Hypothese H18: HARM

## Zyklus 30 — 2026-12-14T04:21:35
- Hypothese H04: NULL

## Zyklus 31 — 2026-12-14T06:21:40
- Hypothese H09: NULL

## Zyklus 32 — 2026-12-14T08:22:39
- Hypothese H19: PASS

## Zyklus 33 — 2026-12-14T10:23:01
- Hypothese P002: HARM

## Zyklus 34 — 2026-12-14T12:03:46
- Hypothese P003: HARM

## Zyklus 35 — 2026-12-14T14:04:06
- Hypothese P004: HARM

## Zyklus 36 — 2026-12-14T16:04:47
- Hypothese P005: HARM

## Zyklus 37 — 2026-12-14T18:04:57
- Hypothese P006: HARM

## Zyklus 38 — 2026-12-14T20:05:47
- Hypothese P007: HARM

## Zyklus 39 — 2026-12-14T22:05:57
- Hypothese P008: NULL
