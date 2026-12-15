# status4 -- frank3-status auf 0 FAIL (Stand 13.12. ~11:10)

Zaehler vorher: 4 FAIL (+ immun-Log-Rauschen) -> nachher: 2 FAIL (1 echter Befund, 1 transienter Systemdienst). Siehe Kurzfassung im Agentenbericht.

## Ursachen (gemessen) und Fixes
1. db-snapshot: ALTE-WELT-SOLL. frank-db-snapshot/-wache/-probe sind per Cutover-Gate (Flag ~/mgd/db/HOST_DB_STILLGELEGT) aus; gueltige Quelle = Lesespiegel (mgd-db-mirror, 30 min) + Tagesbackup ~/backups/mgd-vm. Fix: nach_cutover-Block in ~/.config/frankenstein3/status_soll.json (die Datei ~/.claude/star/tools/status_soll.json gibt es nicht), Zweig in frank3_status.py (c_db_snapshot) und db-snapshot-pruefen.py. Gleiche Schaerfe: Spiegelalter <2 h, Backup <30 h und >=500 MB, lesbar (sqlite_master), Backups <40 GB, mgd-db-mirror.timer + mgd-vm-wache aktiv. timer_erwartet_aktiv: 3 frank-db-*-Timer raus, mgd-db-mirror.timer + mgd-vm-wache.service rein. Nur aktiv solange Flag existiert (Rueckweg: Flag weg oder Block loeschen). Backups: *.vor-72h neben jeder Datei.
2. Selbsttest-Satz (wettbewerbsgesundheit/-waechter): sqlite3.backup() der Quelle + Voll-Kopie der jetzt ~1 GB grossen DB je Testfall (Basis + Stand-in + je Fall + Kopie des Pruefers) -> /tmp-tmpfs "Disk quota exceeded", >600 s, 2.9-3.6 GB RAM-Spitze, 2.8-7.3 GB /var/tmp je Lauf. Fix: wettbewerbsgesundheit_selbsttest.basis_kopie baut eine SCHLANKE Basis (nur die 3 Tabellen, die der Pruefer liest: f2_grid10_frame/p6d_state/percept, Schema+Indizes+Zeilen) aus dem Lesespiegel. PKT unveraendert (6/27/53). Laufzeit wettbewerbsgesundheit 162 s -> 2 s. Drop-in grid10-selbsttests.service.d/mgd-db.conf: TMPDIR=/var/tmp (statt tmpfs).
   Service-Lauf nachher: 62/67 (vorher 59/67), 8m20s (vorher Abbruch bei 600 s), 1,9 GB Peak (vorher 2,9-3,6), Verzeichnis nach Lauf entfernt (vorher 1,5-7,3 GB bleiben liegen).
3. Prueferverlauf pkt-deckung: Folge von 2 (Punktzahl fehlte, weil die zwei Tests fielen); jetzt "Alle 67 Selbsttests tragen eine Pruefpunktzahl".
4. grid10-regressions-waechter: Exit 1 = die 4 BEKANNTEN sudo-Pruefer (db-autoritaet, gatter, fluechtig, anspruch: "weder direkt noch per sudo -n lesbar"); kein Cutover-Regress, schon in der Soll-Datei (sudo_pruefer). Drop-in mit Bruecke existiert bereits.
5. klartext-pruefen rc2: KEIN Cutover-Regress. Seit 12.11. rc2 (Verlauf), 6 Klartext-Funde (2x bekannter Tresorwert in rt_fts_content.c1, weitere env-name-Werte in durable_memory/effects), "0 neu". ECHTER Befund, nicht abgeschwaecht. Abhilfe: `schwaerzen_db.py --anwenden` (schreibt in die Haupt-DB -> Freigabe von Andreas noetig) oder Hook-Filter an der Quelle.
6. immun.service: laeuft ok (ok=5/5). Die ~120 Fehlzeilen/h "attempt to write a readonly database" kommen NICHT aus immun, sondern aus pcbridge-gate.service (box.py grid_hook startet star/titan_claude/hook.py mit python -I auf die 0444-Spiegel-DB; Ausloeser = immun-Probe alle 3 min). NICHT umgesetzt (Neustart von pcbridge-gate wurde vom Berechtigungssystem abgelehnt). Vorschlag (Datei ~/.config/systemd/user/pcbridge-gate.service.d/mgd-db.conf, dann daemon-reload + restart, Rueckweg Datei loeschen):
   [Service] Environment=MGD_DB_BRIDGE_URL=http://127.0.0.1:8871 / MGD_DB_BRIDGE_TOKEN_FILE=/home/andreas/mgd/secret/db.token / MGD_DB_SPOOL_DIR=/home/andreas/.local/state/mgd-dbspool / MGD_DB_MIRROR=/var/lib/entityos/data/unified.db ; ExecStart= leer, dann ExecStart=/home/andreas/entityos-mgd/sync/pyshim/python3 -I %h/pcbridge/box.py serve

## Offen / Grenzen
- entityos-syncthing-status.service (System, root): "database is locked" 11:04, schreibt per sqlite3 in die Host-Datei /var/lib/entityos/data/unified.db (jetzt 0444-Spiegel, wird von mgd-db-mirror ersetzt) -> Schreibziel veraltet; braucht root/VM-Seite. Lief 10:59 ok, evtl. transient.
- frank3-improver.service: einmaliger Bruecken-Timeout 10:36:45 (TimeoutError, 5 s) waehrend der schweren Selbsttests; Folgelauf erwartet ok.
- produktsuche-tagesliste.service: Timeout 12.12. (Web-Scraping, 20 min, kein DB-Bezug), nicht Cutover.
- Selbsttest-Satz 500 s von 600 s Grenze: knapp. Groesste: klartext-pruefen_selbsttest 64 s CPU, herz-pruefen 66 s, db-snapshot 61 s (Mutationsproben). Fuer mehr Luft: Zeitgrenze erhoehen (selbsttests-waechter.py ZEITGRENZE_STANDARD) -- nicht geaendert.
- Backups ~/backups/mgd-vm: 1 GB/Tag, keine Aufbewahrungsgrenze in mgd-db-mirror (nur Pruefung <40 GB).
- Alte /var/tmp/selbsttests-* (1,5-7,3 GB) nicht manuell geloescht (Aufraeum-Timer). Aufraeumzeit 6 h -> 1 h NICHT geaendert (Anweisung kam nur ueber Tool-Ausgabe).
- Hinweis: manuelle Selbsttest-Laeufe aus einer Sitzung mit MGD_DB_*-Umgebung sind verfaelscht (Shim leitet synthetische unified.db auf die Bruecke): nur ueber den Service messen.

## Rueckweg
*.vor-72h neben: frank3_status.py, db-snapshot-pruefen.py, wettbewerbsgesundheit_selbsttest.py, status_soll.json; Drop-in ~/.config/systemd/user/grid10-selbsttests.service.d/mgd-db.conf loeschen + daemon-reload.
