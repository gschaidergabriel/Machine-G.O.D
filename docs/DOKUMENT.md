# Dokument-Assistent (mgd_dokument)

Machine God kann jetzt den Ablauf, den Claude am 17.12.2026 fuer die PV-Anlage von Hand gemacht hat:
Anhaenge aus Mails holen -> Herstellerdokumente laden und pruefen -> fremdes PDF ausfuellen und unterschreiben -> neue Datei ->
auf einem bestimmten Bildschirm oeffnen.

Code: `guest/opt/mgd/mgd_dokument.py` (laeuft auf dem HOST, wie `mgd_mailsrv.py`). Host-Aufruf: `bin/mgd-dokument`.
VM-Aufruf: `/opt/mgd/bin/mgd-dokument-call` -> Bruecke `10.0.2.100:8876` -> Host `127.0.0.1:8876`.
Tests: `python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_dokument.py` (Attrappen fuer IMAP, D-Bus, HTTP).

## Schritte und Befehle
| Schritt | Befehl |
|---|---|
| Anhaenge (Postfach nur lesend, `[Google Mail]/Alle Nachrichten`, X-GM-RAW, Umlaute -> ASCII, `imageNNN.png` weg) | `mail-anhaenge --suche "..." [--ziel NAME]` (neuer leerer Ordner) |
| Herstellerdokumente laden (nur http(s), keine privaten Adressen, neuer leerer Ordner) | `hole URL... [--ziel NAME]` |
| steht das Modell wirklich drin? (pdftotext, ohne Gross/Klein/Leerzeichen/Bindestrich) | `pruefe PDF "Primo 8.2-1" ...` |
| Positionen ansehen (aendert nichts) | `felder PDF --rolle Netzbenutzer` |
| ausfuellen (Ort, Datum, weitere Felder der eigenen Rolle) + Kontrollbild | `fuellen PDF --rolle Netzbenutzer [--ort] [--datum] [--feld "Name:=..."]` |
| Position pruefen ohne Unterschrift: roter PROBE-Platzhalter | `fuellen ... --probe` |
| unterschreiben | `fuellen ... --unterschrift` -> Freigabe-ID -> Andreas bestaetigt -> `fuellen ... --unterschrift --freigabe ID` |
| oeffnen (papers + D-Bus-Erweiterung Fensterlage) | `oeffnen PDF --bildschirm "rechts oben"` oder `fuellen ... --oeffne "rechts oben"` |

Bildschirme: `links` (HDMI-1 Samsung), `mitte` (DP-1 AOC), `rechts oben` (DP-2 QMX), `rechts unten` (DP-3 Iiyama); Aliase wie `qmx`, `dp-2`.
Oeffnen nur, wenn der Auftrag es verlangt; `fuellen` oeffnet nie von allein.

## Positionsfindung
`pdftotext -bbox-layout` liefert die Wortrechtecke; die duennen waagrechten Striche kommen aus `get_drawings()`. Die Rollenbeschriftung
(z. B. "Netzbenutzer") wird auf der Seite gesucht, die Strichlinie direkt darueber ist die Unterschriftslinie und gibt die Spalte vor.
`Ort:`/`Datum:` werden in genau dieser Spalte unter der Beschriftung gesucht, der Text kommt rechts davon auf die Basislinie.
Das Unterschriftsfeld liegt ueber der Linie und unter dem naechsten Text darueber. Ohne Strich wird die Spalte aus den Nachbar-
Beschriftungen derselben Zeile abgeleitet. Das Overlay ist Vektor (PyMuPDF `insert_text`), die anderen Seiten bleiben unveraendert.

## Harte Regeln (im Code erzwungen)
- Unterschrift nur nach Freigabe: Anfrage (`freigaben/<id>.json`: PDF, sha256, Rolle) -> Andreas bestaetigt am Host mit
  `bin/mgd-dokument freigeben ID --beleg "<sein Wortlaut>"` -> gilt fuer genau dieses PDF (sha256), diese Rolle, einmal, 60 min.
  Die VM-Bruecke hat KEINE Freigabe-Route; Machine God kann sich nicht selbst freigeben.
- Nur eigene Rollen (Netzbenutzer, Anlagenbetreiber, Antragsteller, ...). Anlagenerrichter, Elektrofachkraft, Arzt, Behoerde,
  Zeuge, Notar, Netzbetreiber ... werden verweigert (keine Unterschrift, keine Angaben), auch fuer `--feld`.
- Jede Verwendung steht in `~/mgd/dokument/protokoll/unterschrift.jsonl` (Zeit, Datei, sha256 vorher/nachher, Feld, Freigabe).
  Das Unterschriftsbild wird nur im Speicher verarbeitet, nie ausgegeben oder kopiert, nur in das Ergebnis-PDF gesetzt.
  Das Kontrollbild (80 dpi, `~/mgd/dokument/kontrolle/`) zeigt die fertige Seite und bleibt am Host.
- Nichts wird versendet. Postfach: `select(readonly=True)`, `BODY.PEEK`. Ablage nur als neue Datei (`xb` bzw. Hardlink), Original bleibt.

## Einspielen (offen, braucht Andreas' Ok)
1. Host: Bruecke starten (`bin/mgd-dokument serve`) oder Unit `host/dokument/mgd-dokument.service` installieren.
2. VM-Start: in `bin/mgd` die guestfwd-Zeile `guestfwd=tcp:10.0.2.100:8876-cmd:$ROOT/bin/mgd-omni-conn 8876` ergaenzen (wie 8866) und die VM neu starten.
3. Image: `guest/opt/mgd/bin/mgd-dokument-call` per MANIFEST in die VM (`mgd sync`/Image-Update).
4. Optional: Desk-Knopf "Freigeben" fuer die Unterschrift (heute nur ueber den Host-Befehl).
