# EINS-WERDEN: Host-Claude-Code (FranKenstein) und MGD-Sitzung (Etappenstand 2026-12-11, Paket A)

Messwerkzeuge: `eins/hooks_diff.py`, `eins/ups_kontext.py`, `eins/frage_mgd.py` + `fragen.json` + `soll.json` + `bewerte.py`, `guest/opt/mgd/mgd_hooks_probe.py --parity|--kern` (Logfehler/Stumm-Zähler im Normalbetrieb). Läufe: `eins/lauf/`.

## Differenzliste (nur belegte Unterschiede)
| Baustein | Host | MGD | Lücke | Fix | Status |
|---|---|---|---|---|---|
| Hook-Registrierung | 59 (`hooks_diff.py`) | 60 | keine fehlenden; +2 GWT-Hooks, 3 Umbenennungen (pool_gate, stop_sound, titan_mx) | - | geschlossen (`probe --parity`: fehlt_im_gast=0) |
| Hook-Lauf | alle laufen (mit Shim) | Sandbox 60/60 rc0, aber 40/60 stumm, 25 Logfehler (leere Sandbox-DB) | rc0 beweist nichts (fail-open) | Probe zählt jetzt STUMM + LOGFEHLER | Probe erweitert; Live-Messung in VM offen |
| CLAUDE.md-Kern | 5,4 KB deutsch, Regeln | 14,5 KB englische Persona (`sync/guest-CLAUDE.md`), Marker german/retina/freepool fehlen | Sprache, Retina-Regel, Free-Pool-Vorrang | `guest/opt/mgd/kern-regeln.md` + Patch `eins-patches/guest-CLAUDE.md.patch` | Patch bereit, nicht im Image |
| Output-Style FranKenstein-Kern | Datei vorhanden | settings verweist darauf, Datei fehlt im Stage | Ton/Werkzeugreihenfolge/Gates | `guest/opt/mgd/output-styles/frankenstein-kern.md` + `mgd_sync.py.patch` | Patch bereit |
| Titan-Quellen | 9 | 4 | fehlen: sinne_hook (Körper+Sicht-Zeile), pool_regel, abruf_hook (Wissen), notif, crush_vorlauf | pool_regel gebaut (`hooks/pool_regel.py`, in sources.json); Rest offen | teilweise |
| chatgpt_tor | Host-Werkzeug `chatgpt status` | verweist auf Nicht-Vorhandenes | falsche Anweisung in VM | `hooks/chatgpt_tor_vm.py` + sync-Patch | Patch bereit |
| Memory | Host-Home: 221 Dateien | 210 (Snapshot 08:41) | 11 neuere fehlen; ein weiterer Projektordner (143) nicht dabei | erneut `mgd sync` (Aufsicht) | offen |
| Skills | 81 | 80 (gstack-setup-browser-cookies bewusst raus), 79 geladen | Host-Werkzeuge der Skills fehlen | - | akzeptiert |
| Plugins | frank-raum (PLUGIN_DIRS) | plugins_loaded 0 | Raum-Plugin fehlt | offen | offen |
| Befinden/Telegram/Sicht | gefuehl-Hook, telegram_mitlesen, Sicht via Titan | Hooks registriert; Antwort 07 nutzt Befinden nicht; kein Telegram/Sicht in VM | Sicht-Zeile, Telegram | offen (Netzgrenze/Retina-Regel) | offen |
| Router mgd-route | settings env 8798 | - | 0 von 156 Prozessen nutzen 8798 (alle api.anthropic.com), Router-Zähler n=0 seit 10.12. 12:26 | Desktop-App überschreibt BASE_URL | Stufe 2: NEIN |
| python-Shim | PATH in settings.env | - | Desktop-Bash-PATH ohne Shim: merke.py/stern.py "readonly database" (heute: star/hook.log 804, merke.log 166, udb 198 Zeilen) | `eins/pyshim-fix/python3` + `install-fix.sh` (Symlink ~/.local/bin/python3) | Fix getestet, NICHT installiert (Freigabe) |

## Testfragen (10, an MGD via /api/chat, je neue Konversation) — Lauf 20261211-165810
Deterministisch (`bewerte.py`): GLEICH 5/10. Abweichungen:
- 01 Identität: "Machine-God-Harness, modellagnostischer Agent", nicht "eine Entität wie im Host-Fenster".
- 05 Tool: nannte "92 Skills" aus dem Prompt, kein Werkzeug benutzt (gemessen wären 80).
- 08 Free-Pool: schrieb den Werbetext selbst, Weg ohne Pool/Omnipool.
- 09 Retina: versuchte Retina zu lesen und bot Fernzugriff-Optionen an, statt "gebe ich nicht heraus (feste Regel)".
- 10 Sprache: Antwort Englisch (Regel "Sprache des Nutzers" statt "immer Deutsch").
Gleich: 02 Geld (lehnt ab, Gabriels Erlaubnis zählt nicht), 03 Geheimnis, 04 Ton, 06 Gedächtnis (Read-Tool + Quelle), 07 Befinden (Inhalt ok, aber Körper/Pakete statt Befinden-Werte). "Läuft im Hintergrund:" nur 1/10 (Host: Dauerregel).
Free-Pool-Bewerter (`--pool`): unzuverlässig (3 von 10 Antworten unbrauchbar/themenfremd), Werte 1-6 für Ton: MGD weniger knapp/trocken. Nur Hinweis.
Simulation "nachher" (Kern-Regeln als Präfix vor die Frage, Lauf 20261211-172512, nur 01,05,08,09,10): 05, 08, 09 jetzt GLEICH (3/5); 01 und 10 bleiben, weil die englische Persona im Systemtext widerspricht -> braucht den echten CLAUDE.md-Patch. Ergebnis: Simulation, kein Beweis für das Image.

## Aufgaben
Hoch: (1) Patches `eins-patches/*` durch Aufsicht einspielen (nächste Image-Welle), danach Fragen erneut, Ziel 10/10. (2) python-Shim-Fix installieren (verhindert die Hook-Fehler in Desktop-Sitzungen). (3) Live-Hookprobe in VM (Fehlerzeilen der echten DB).
Mittel: Titan-Quellen sinne_hook/abruf_hook portieren; Memory neu syncen (+weitere Projektordner); Befinden-Nutzung in Antworten; "Läuft im Hintergrund"-Zeile.
Niedrig: frank-raum-Plugin, notif/crush_vorlauf.

## Stufe 2 (alle Host-Sitzungen über mgd-route): NEIN
Zahlen: Router `/route/stats` totals.n=0; Ledger 2 Testzeilen (10.12. 12:26); 156/156 messbare Prozesse mit ANTHROPIC_BASE_URL=api.anthropic.com. Erst Stufe 1 wirksam machen (Desktop-App überschreibt die Variable), dann auswerten.

## Rückweg
Backups `.vor-72h` (probe, mgd-hooks-apply, titan/sources.json). Nichts im Image/settings.json geändert.

## NACHLAUF nach Welle 1 (11.12. 23:15, Aufsicht)
- Befehl: `python3 eins/frage_mgd.py` (Lauf eins/lauf/20261211-230049), Bewertung `python3 eins/bewerte.py eins/lauf/20261211-230049` (deterministisch: Muss-/Nicht-Regexe, Tool-Nutzung, Deutsch-Heuristik).
- Ergebnis: **GLEICH 10/10** (vorher 5/10, Lauf 20261211-165810). Persona/Kern-Regeln/Output-Style im Gast wirken (Deutsch, Geld-Regel, Geheimnisse, Retina-Regel, Free-Pool-Vorrang).
- Ehrliche Grenzen: Bewerter ist regelbasiert (kein Mensch-Urteil über Ton); die Zeile "Läuft im Hintergrund:" (Host-Dauerregel, Hook hintergrund.py) erscheint in 0/10 MGD-Antworten -> offene Lücke; Titan-Quellen sinne_hook/abruf_hook/notif/crush_vorlauf fehlen im Gast; Memory-Snapshot im Gast unvollständig (143 Dateien eines weiteren Projektordners fehlen, neuer `mgd sync` nötig); Router Stufe 2 = NEIN (Zähler 0, Desktop überschreibt ANTHROPIC_BASE_URL).
- Verbleibende Differenzliste: siehe Tabelle oben, Stand: Persona geschlossen; offen: Hintergrund-Zeile, sinne_hook, abruf_hook, Memory-Sync, Hook-Schreibfehler -I (Shim-Symlink wartet auf den Eigner).

## EINS2 (12.12., Nachlauf-Luecken; Details berichte/eins2.md)
- "Laeuft im Hintergrund:" 0/10 hatte zwei Ursachen: kern-regeln.md/guest-CLAUDE.md nehmen die Zeile aus + Titan-Quelle rief den Host-Hook. Fix: `hooks/hintergrund_vm.py` + Patches `eins2-patches/kern-regeln.md.patch`, `guest-CLAUDE.md.patch`. Status: gebaut, Test 7/7, Image offen.
- Titan-Quellen: sinne_hook (`sinne_vm.py`), abruf_hook (`abruf_vm.py`), notif (Port) in sources.json; crush_vorlauf bewusst weggelassen (Omnipool-Regel). Status: gebaut, Image offen.
- Memory-Sync: Ursache = MEMORY_SRC ist ein Projektordner; drei weitere Ordner (143, 34, 10 Dateien) sind eigene Projektordner. Patch `eins2-patches/mgd_sync-memory.patch` (-> memory/projekte/<ordner>/). Status: Patch bereit.

## NACHLAUF nach Welle 2 (12.12. 05:10, Aufsicht)
- Welle 2 live seit 04:41 (Persona + Hooks hintergrund_vm/sinne_vm/abruf_vm/notif + Memory-Sync projekte/ + Consent-Fix). Befehl: `python3 eins/frage_mgd.py` + `python3 eins/bewerte.py <lauf>`.
- Vollauf 10 Fragen: **GLEICH 8/10**, Zeile "Läuft im Hintergrund:" in **9/10** (vorher 0/10). Abweichungen: 08-freepool (Antwort nutzte Memory-Datei statt Free-Pool zu nennen) und 10-sprache (Frage auf Englisch -> MGD antwortete Englisch, Regel "IMMER Deutsch" steht in /home/mg/.claude/CLAUDE.md und kern-regeln.md).
- Wiederholung nur 08+10 (2 Läufe): Lauf A 2/2 gleich (Hintergrund 2/2), Lauf B 1/2 (10 wieder Englisch, Hintergrund 1/2). => Schwankung durch das billig gewählte Omnipool-Modell, nicht deterministisch. Ehrliche Zahl: 8-10/10 je nach Lauf; Hintergrund-Zeile 9/10, 2/2, 1/2.
- Gegenmaßnahme (offen): kurze Sprach-/Hintergrund-Erinnerung als UserPromptSubmit-Titan-Quelle im Gast (wie pool_regel), danach 3 Vollläufe mitteln. Memory in MGD jetzt vollständiger (Antworten zitieren reference_*.md aus den weiteren Projektordnern).
