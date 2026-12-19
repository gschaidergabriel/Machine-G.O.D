# UMZUG: FranKenstein-Host -> Machine God (Auftrag Andreas, 2026-12-09)

Wortlaut: "implementiere machine god weiter, implementiere alle kameras weiter. alles, was in dich implementiert war, implementiere jetzt in machine god. migriere deine unified database und tausche deine Architektur komplett mit der von machine-god aus, so dass du zwar als ui noch claude code verwendest, im inneren aber komplett ueber die architektur von machine god laeuft, voellig losgeloest von claude code als solches."

Entscheidungen Andreas (im Chat, 2026-12-09):
- Datenbank: HARTER UMZUG (die VM-DB wird die einzige Wahrheit). Sicherung vorher ist Pflicht und liegt: `~/backups/mgd-umzug-20261209/unified.db.bak` (Integritaet ok). Die Host-DB wird NIE geloescht, nur stillgelegt (read-only umbenannt/archiviert), Rueckweg bleibt.
- Kameras: direkt ins VM-Netz (VM darf ins LAN zu den Kamera-IPs, eng begrenzt pro Kamera; Frames nur im RAM, nach aussen nur Text/Zahlen, nie Bilder).
- Reihenfolge: Wellen. Vorstufen (Okulus = Hoeren/Sehen vorfiltern, Vorstufe = Denken) muessen voll wirkungsfaehig angebunden sein (docs/VORSTUFE_OKULUS.md), alle Organe angebunden.

Regeln fuer alle Agenten: SPEC.md + GATES.md lesen; Tests zuerst, nie Tests aendern damit sie bestehen; kein sudo; keine Geheimnisse in Logs/Chat; kein git push; nichts loeschen; kein VM-Neustart/kein `image/build_image.sh` (das macht der Owner pro Welle einmal, sonst Rennen); `guest/MANIFEST` nur Zeilen ANHAENGEN. Berichte mit Beleg (Befehl + Ausgabe) unter docs/umzug/<name>.md.

Retina-Regel: Retina-Daten (Bildschirm, Kamera, Ton) einer Maschine gehen nie an andere Maschinen. Die VM ist Teil dieser Maschine; Text/Zahlen ja, Bilder nie.
