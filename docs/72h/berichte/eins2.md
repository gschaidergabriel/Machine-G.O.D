# eins2: Eins-werden-Luecken Hintergrund-Zeile, sinne/abruf/notif, Memory-Sync (12.12.)
Paket paket-1797027135419-0e19ee. Status: Code gebaut + Sandbox-getestet; NICHT im Image (Aufsicht: naechste Welle). VM nicht angefasst.

## Kurzfassung
- Ursache "Laeuft im Hintergrund" 0/10 gemessen: (a) `guest/opt/mgd/kern-regeln.md` Z.38 und sync/guest-CLAUDE.md Z.119 NEHMEN die Zeile ausdruecklich aus ("Nur in der Host-Sitzung ... bewusst ausgenommen"); (b) Titan-Quelle `hintergrund` rief den Host-Hook star/tools/hintergrund.py (liest Architekt-Log, systemctl --user, Host-Prozessnamen) -> im Gast falsche/leere Daten.
- Fix: `hooks/hintergrund_vm.py` (Gast-Daten: Ledger, Arbeitspakete, mgd-Prozesse, Timer; Hook-Kopf formuliert die Dauerregel) + Patches `kern-regeln.md.patch`/`guest-CLAUDE.md.patch` (Ausnahme raus, Dauerregel rein). Beides noetig.
- Neu: sinne_vm.py, abruf_vm.py, orchestrator/hooks/notif.py (Port), sources.json (+sinne_hook, abruf_hook, notif; hintergrund -> VM-Fassung). crush_vorlauf bewusst weggelassen.
- Memory-Ursache gemessen: MEMORY_SRC = EIN Projektordner (`-home-andreas`, 221 Dateien); Feldkirchen-Au ist ein eigener Projektordner `-home-andreas-ANDREAS-PC-PRIVAT-Bauprojekte-120711-Feldkirchen-Au/memory` (143 Dateien), `-home-andreas-seimensch-redesign` (34), `-home-andreas-andreas-claude` (10) -> werden nie kopiert. Patch `mgd_sync-memory.patch` kopiert sie nach `.../memory/projekte/<projektordner>/` (gleicher Geheimnisfilter; Simulation Feldkirchen: 4 von 143 vom Filter verworfen; Abschalten MGD_MEMORY_EXTRA=0). `abruf_vm.py` durchsucht rekursiv alle `projects/*/memory/**.md`, findet sie dann.
- Entscheidung fuer Andreas/Aufsicht: Feldkirchen-Au liegt unter "ANDREAS-PC-PRIVAT"; Patch kopiert es standardmaessig (Gast ist Andreas' eigene VM). Wer das nicht will: MGD_MEMORY_EXTRA=seimensch,andreas-claude.

## Dateien (neu/geaendert)
- guest/opt/mgd/hooks/hintergrund_vm.py, sinne_vm.py, abruf_vm.py (neu); guest/opt/mgd/hooks/orchestrator/hooks/notif.py (neu, Port); guest/opt/mgd/test_mgd_hooks_eins2.py (neu)
- guest/opt/mgd/hooks/titan/sources.json (Backup .vor-72h war schon vorhanden): Quellen jetzt pool_regel, sinne_hook, abruf_hook, notif, merke_spur, raum_sicht_hook, hintergrund (VM), retrieval
- docs/72h/berichte/eins2-patches/: MANIFEST.add (5 Zeilen), mgd_sync-memory.patch, kern-regeln.md.patch, guest-CLAUDE.md.patch (alle `patch --dry-run -p1` sauber)

## Hooks im Detail
- sinne_vm: Koerper-Zeile aus /proc (Last, RAM, Platte, Uptime), Sicht-Zeile NUR Text aus Okulus (okulus_zustand 'line', <=15 min alt, sonst "nichts behaupten"); nie Bilder, nie fremde Retina. DB ~/.local/share/gwt-immune/okulus.db (mode=ro).
- abruf_vm: Stichwortsuche (idf, Kopf name/description x5, Abdeckung, Textwoerter nur mit >=3 Treffern), Fallback `durable_memory` der unified.db; Herkunft (Datei/Tabelle) wird genannt; Geheimnismuster nie ausgegeben; 2 s harte Grenze. Messung ~0,18 s (364 Dateien). Grenze: lexikalisch, Praezision begrenzt ("Backup" traf ein PV-Dokument mit Backup im Kopf).
- notif: im Gast nur Ledger-Pflege (task-notification) + Wiederanlauf-Block; Port mit mgd_hookenv-Kopf. Hinweis: mgd_hookenv setzt ORCH_HOME auf ~/.claude/orchestrator, bei Host-Test liest der Hook deshalb den echten Host-Ledger (nur lesend bei normalem Prompt).
- crush_vorlauf: weggelassen (1224 Zeilen, Free-Provider-Schluessel/Netz am Host, im Gast gilt "LLM nur Omnipool"; pool_regel deckt den Free-zuerst-Vorrang ab).

## Messungen
- Tests: `python3 -m pytest -q guest/opt/mgd/test_mgd_hooks_eins2.py` -> 7 passed (Hintergrund Form/Inhalt/fail-silent, Sinne Koerper+Sicht+veraltet, Abruf Treffer/Skip/Fallback, sources.json-Skripte existieren, notif still).
- Gesamtlauf guest/opt/mgd: 869 passed, 2 failed (test_mgd_hooks.py::test_all: frank3_reentry FAIL + "no such table pool_routing"; test_mgd_improver.py::test_all). Mit zurueckgesetzter sources.json (.vor-72h) faellt test_mgd_hooks.py gleich -> VORBESTEHEND, nicht von mir.
- `mgd_hooks_probe.py --parity ~/.claude/settings.json --kern`: PARITY host=58 guest=58 fehlt_im_gast=0 (Settings-Ebene; Titan-Quellen stehen nicht in settings).
- Vorher VM (Welle 1 live, Lauf eins/lauf/20261212-024030, nur 07,09): GLEICH 2/2, "Laeuft im Hintergrund:" 0/2 (Nachlauf 11.12.: 0/10). Nachher: erst nach naechster Welle (Aufsicht); Ziel x/10 = 10/10 mit `python3 eins/frage_mgd.py` + `bewerte.py`, sparsam erst 07,09.
- Host-Sandbox: Hook-Ausgabe hintergrund_vm --hook 0,11 s; sinne_vm liefert Koerperzeile mit Messwerten.

## Einspielen (Aufsicht, naechste Welle)
1. MANIFEST.add an guest/MANIFEST anhaengen. 2. `patch -p1 < eins2-patches/mgd_sync-memory.patch` (sync/mgd_sync.py), kern-regeln.md.patch, guest-CLAUDE.md.patch. 3. `mgd sync` + Image-Welle. 4. Danach frage_mgd 07,09 (dann alle 10), Memory-Dateien im Gast zaehlen (`find ~/.claude/projects/-home-mg-workspace/memory/projekte -name '*.md' | wc -l` soll ~180 sein).
Rueckweg: sources.json.vor-72h zurueckkopieren; neue Dateien loeschen; Patches nicht anwenden.

## Offene Punkte / Grenzen
- Wirkung im Gast erst nach Welle messbar; ob das Modell die Zeile dann in 10/10 setzt, ist offen (Hook + Regel sind beide noetig, Hook allein reichte nicht, weil Regel sie ausnahm).
- Okulus-DB-Pfad im Gast (gwt-immune/okulus.db) aus mgd-gui.py abgeleitet, nicht in der VM gemessen.
- Host-Mirror-DB entityos_arbeitspaket dient nur als Test; im Gast gilt die dortige unified.db (Tabelle muss existieren, sonst "nicht ermittelbar" statt Raten).
