# Bericht Paket E: 2-Stunden-Selbstverbesserungsloop (mgd72-loop)

Stand 2026-12-11 ~17:10. Beschreibung, Registerliste, Protokollformat, Aktivierung: `docs/72h/LOOP.md` (endet mit `LOOP_RESULT: READY`).

## Geliefert (alles neu, nichts Bestehendes veraendert, kein Image-Eingriff, kein VM-Neustart)
- `guest/opt/mgd/mgd_loop.py` (Befehle `seed`, `status`, `once [--dry]`, `run [--no-propose]`, `apply ID`, `rollback ID`, `combine`)
- `guest/opt/mgd/test_mgd_loop.py` (28 Faelle, JSON-Format)
- `loop/mgd_loop_bench.py` (4 Bench-Adapter auf den echten Organ-Funktionen), `loop/hypothesen.json` (14 Startkandidaten)
- `guest/mgd-loop.service` + `guest/mgd-loop.timer` (OnBootSec=15min, OnUnitActiveSec=2h, Persistent=true, Nice=15, MemoryMax=600M, TimeoutStartSec=600, RestrictAddressFamilies=AF_UNIX AF_INET + IPAddressDeny=any/Allow=localhost)
- Patches fuer die Aufsicht: `docs/72h/berichte/loop-patches/MANIFEST.add` (6 Zeilen), `inject_welle.LINKS.patch.txt`, plus die Patchdateien der Probelaeufe (H01, H10)
- Host-Probelaeufe (Kopien, nicht live): `loop/probe/` (3 Zyklen: `protokoll-probe-3.md`; 24 Zyklen: `protokoll-voll-24.md`, DBs `probe.db`/`voll.db`)

## Belege (gemessen)
- `python3 guest/opt/mgd/test_mgd_loop.py` -> 28 von 28 PASS (Registerlauf, Schattenisolierung, Schwelle, NULL, HARM per Waechter und per Hauptmetrik, Holdout blockiert Uebernahme, Rollback, Settle-Fehler -> Rollback, Whitelist, Omnipool-Vorschlag gueltig/ungueltig, ungeprueftes Kandidatenziel ohne Patch, Wiederholung mit neuem Seed-Block, Kombination, 3 Zyklen, CLI, `systemd-analyze verify` rc=0 ohne Meldung, kein Netz-/Exec-Code). Test auch gegen die Gast-Verzeichnisstruktur (/opt/mgd + loop/) simuliert: 27/28, einziger Rest war meine unvollstaendige Unit-Kopie im Simulationsordner.
- Host-Probelauf 3 Zyklen: H01 PASS (event_recall 0.833 -> 0.979, +17.5 %, Holdout +6.4 %), H05 NULL (+0.6 %), H10 PASS (ignition_f1 0.498 -> 1.000, Holdout +125.8 %). Alle Zyklen `live_unchanged=1`.
- Probelauf 24 Zyklen: 14 Startkandidaten + 10 Wiederholungen; PASS bestaetigt: H01, H10, H11 (+30 %, Holdout +5.7 %); HARM: H12 (Allostase stark: Haupt +184 %, aber Waechter akute Antwort 0.29 -> 0.20, Toleranz 0.03), H13, H02 (Recall -12.5 %), H03 (saisonales Residuum -5 %); NULL: H04, H05, H06, H07, H08, H09, H14. Wiederholung H01 auf neuem Seed-Block: +4.5 % (knapp ueber der Schwelle; Holdout +14.6 %): der Effekt streut je nach Seeds.
- Zyklusdauer 0.02-0.3 s, Spitze 25 MB RSS (`/usr/bin/time -v`), Summe 24 Zyklen 2.5 s. Grenzen laut Auftrag: < 10 min, MemoryMax 600M.
- Quellen: Kandidaten per arXiv-API/Crossref-Titel und HTTP 200 geprueft (14 Eintraege; je Eintrag arXiv oder DOI). Die ersten Free-Pool-Vorschlaege hatten erfundene arXiv-IDs: nicht uebernommen. Zwei Links (GitHub-Repo, ein Metaplastizitaets-DOI) 404: gestrichen.

## Rueckweg
Nichts ist aktiv. Dateien loeschen oder die 6 MANIFEST-Zeilen weglassen; im Gast `systemctl disable --now mgd-loop.timer`; `rollback ID` stellt `overlay_live.json` wieder her.

## Offene Punkte / Grenzen
- Aufsicht: MANIFEST-Zeilen + LINKS-Eintrag in die naechste Welle; danach `python3 /opt/mgd/test_mgd_loop.py` in der VM. Ohne Omnipool-Schluessel laeuft der Loop ohne Vorschlag (kein Fehler).
- Kein Organ liest `overlay_live.json`; PASS-Overlays (H01, H10, H11) sind Patch-Vorschlaege. Mechanismen mit Code brauchen Eingriff im Organ (nicht mein OWNS-Bereich).
- Synthetische Strome; Ergebnisse (v.a. H10) sind optimistisch und nur Vorschlaege. Die Omnipool-Vorschlagsstrecke ist nur mit einem Fake-LLM getestet, nicht live (Host: `omni.key` nicht gelesen).
- Hinweis: `test_mgd_improver.py` schlaegt auf dem Host bei `seed_idempotent`/`seed_keeps_existing_mode` fehl (unabhaengig von meinen Dateien, nicht angefasst).

## Kurzfassung (3 Zahlen)
1. 28/28 Tests PASS, `systemd-analyze verify` rc=0.
2. 24 Probezyklen: 3 bestaetigte Gewinne (H01 +17.5 %, H10 F1 0.50 -> 1.00, H11 +30 %), 4 HARM, 7 NULL, jedes Mal Live-Dateien unveraendert.
3. Zyklus 0.02-0.3 s, 25 MB RSS (Limit 10 min / 600 MB).
