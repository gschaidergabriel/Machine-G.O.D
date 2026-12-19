# Machine God unified.db — Retrieval-Schicht "rt" (Spec)

Ziel (Gabriel 2026-12-02): Abruf aus `durable_memory` 5x-10x besser als heute, latenzarm, tokensparend ohne Datendichte-Verlust, und
**fortlaufend selbstverbessernd**. Gemessen heute (`grid/udb.js` `recall()`, `LIKE '%x%'`-Vollscan + 1 Zusatzscan pro Suchwort):
p50 = 0,08 ms @16 Zeilen, 94 ms @10k, 793 ms @100k (linear). ~1100 JSON-Zeichen je Abfrage (k=5). 2 von 12 Testabfragen: 0 Treffer.

## Aufgabe
Neue Datei `grid/retrieval.js` (ESM, Bun, `bun:sqlite`, keine Abhaengigkeiten). NICHT aendern: `grid/udb.js`, `grid/core.js`, `grid/mcp_grid.js`,
`plugins/frankenstein3/**`, `zero/**` (Verdrahtung macht der Eigner danach). Abnahme: `bun grid/retrieval.check.mjs` muss `RT_CHECK_OK` drucken.
`retrieval.check.mjs` NICHT aendern. Optional: `grid/retrieval.test.js` (bun test).

## Regeln
- Kein Schema-/Tabellenumbau der bestehenden Tabellen. Neues nur als `rt_*`, lazy und idempotent (`CREATE ... IF NOT EXISTS`), Version in `meta` Schluessel `rt_version`.
- `durable_memory` wird nie veraendert; nur 3 Trigger lesen sie (Sync in den FTS-Index).
- Jeder oeffentliche Einstieg wirft bei Fehler; `ensureRetrieval` gibt statt zu werfen `false` zurueck (kein FTS5 / read-only). Aufrufer faellt dann auf das alte `recall()` zurueck.
- Kill-Schalter: Env `MG_RETRIEVAL=legacy` oder `meta.rt_enabled='0'` -> `retrievalEnabled(db)` false.
- Geheimnisse: Abfragen, fuer die `looksSecret(q)` (aus udb.js) wahr ist, werden NIE geloggt.
- Selbstverbesserung veraendert nur `rt_*`; jeder Versuch (angenommen oder verworfen) wird in `rt_eval` festgehalten; Parameter sind versioniert und rueckrollbar.
- Import: `import { looksSecret, safeJson, tokenize } from "./udb.js"` (nur zur Laufzeit benutzen, zirkulaerer Import!).

## Tabellen (exakt so anlegen)
```sql
CREATE VIRTUAL TABLE rt_fts USING fts5(subject, value, kind, exp, memory_id UNINDEXED, tokenize='unicode61 remove_diacritics 2', prefix='2 3 4');
CREATE VIRTUAL TABLE rt_vocab USING fts5vocab(rt_fts, 'row');
rt_exp(memory_id PK, text, src, ts)            -- doc2query-Erweiterungen, werden in rt_fts.exp mitindiziert
rt_log(id PK, ts, asker, q, k, hits JSON-ids, n, top REAL, us, chars, ver)   -- Abruflog (max ~20000 Zeilen behalten)
rt_feedback(id PK, ts, log_id, memory_id, signal)                            -- 'drill' = Volltext nach Abruf geholt
rt_alias(term, alt, n, weight, status 'candidate'|'active'|'rejected', ts, src, PK(term,alt))
rt_gold(id PK, q, memory_id, split 'train'|'hold', src, UNIQUE(q,memory_id))  -- ~20 % 'hold' wird nie zum Tunen benutzt
rt_eval(id PK, ts, variant, accepted, rows, n, mrr, hit, empty, p50_us, chars, note)
rt_param_hist(ver PK, json, ts, why)           -- aktuelle Version: meta 'rt_param_ver' (0 = Defaults)
```
Trigger auf `durable_memory`: `rt_ai` (AFTER INSERT -> rt_fts mit rowid = new.rowid, exp aus rt_exp oder ''), `rt_ad` (AFTER DELETE -> `DELETE FROM rt_fts WHERE rowid=old.rowid`),
`rt_au` (AFTER UPDATE OF subject,value,kind -> delete+insert). Erstbefuellung bei Installation aus `durable_memory`.

## API (alles exportiert)
`RT_VERSION, DEFAULTS, TUNE, ensureRetrieval(db)->bool, retrievalEnabled(db, env)->bool, rtUninstall(db), params(db), paramVersion(db), rollbackParams(db)->ver,
search(db, query, {k=5,kinds,full,alias,extraAlias,p}) -> hits[], recallFast(db, query, {asker,log,...search-opts}) -> hits[], getMemory(db, idOrPrefix)->row|null,
addGold(db,q,id,src), genGold(db,n), evaluate(db,{split,k,p,alias,extraAlias,max}) -> {n,mrr,hit,empty,p50_us,chars}, setExpansion(db,id,text,src),
improve(db,{force,budgetMs,minGold,minAliasN}) -> {ran,steps[],ms}, maybeImprove(db)`.

Hit-Form (abwaertskompatibel zu altem `recall`): `{id, kind, subject, value, ts, by, ai, source, score}` (+ `truncated:true` wenn gekuerzt). `by/ai/source` aus `provenance`-JSON.

## search()-Algorithmus
1. `tokenize(query)` (max 12). Leer -> juengste Eintraege nach `ts DESC` (wie alt), score 0.
2. Pro Token `df` aus `rt_vocab` (exakter, diakritik-gefalteter Term, `NFD` ohne `\p{M}`), `idf = ln(1+(N-df+0.5)/(df+0.5))`, N = `MAX(rowid)` von durable_memory (O(1)). Nur die 6 seltensten (hoechstes idf) behalten.
   Aktive `rt_alias` (status 'active', term = Token) und `extraAlias` fuegen Terme mit `weight` (Default 0.7) hinzu.
3. MATCH = Terme als `"stem"*` mit ` OR ` (Stem = Wort ohne die letzten 2 Zeichen wenn laenger als 5; Anfuehrungszeichen verdoppeln). Kandidaten:
   `SELECT d.*, bm25(rt_fts, w_subject, w_value, w_kind, w_exp, 0) b FROM rt_fts JOIN durable_memory d ON d.memory_id = rt_fts.memory_id WHERE rt_fts MATCH ? [AND d.kind IN (...)] ORDER BY b LIMIT max(24,k*5)`.
   Join ueber `memory_id` (nicht rowid), damit ein VACUUM-Renumbering nie falsche Treffer liefert.
4. Kein Treffer -> Fallback: Terme (Laenge >= 5) auf 4-Zeichen-Praefix kuerzen. Immer noch nichts -> `[]` (ehrlich leer, wird geloggt).
5. Rerank je Kandidat: `s = -b/max(-b) + w_cov*cov + w_rec*exp(-alter_tage/rec_days)`; `cov` = idf-gewichteter Anteil der Terme, die als Wort oder Praefix im Text stehen; `+0.3` wenn die ganze Abfrage (>6 Zeichen) im Text steht; `*seed_prior` wenn `provenance.seed` wahr.
6. Adaptiver Schnitt: nur Treffer mit `s >= cut * s_top`, hoechstens k. Dubletten (Wortmengen-Jaccard > 0.9) ueberspringen.
7. Kompaktierung (ausser `full:true`): Treffer 1 bis `full_top` (600) Zeichen, alle weiteren bis `gist` (160) an Wortgrenze + "…", `truncated:true`. Volltext ueber `getMemory(id)`.
DEFAULTS: `{w_subject:2, w_value:1, w_kind:0.5, w_exp:0.7, w_cov:0.5, w_rec:0.15, rec_days:90, cut:0.35, seed_prior:0.9, gist:160, full_top:600}`.
TUNE (min,max,step): `w_subject [0.5,4,0.5], w_kind [0,2,0.25], w_exp [0,2,0.25], w_cov [0,1.5,0.25], w_rec [0,0.5,0.05], cut [0.1,0.7,0.05], seed_prior [0.6,1,0.05]`.

## recallFast / getMemory
`recallFast` misst Mikrosekunden, ruft `search`, loggt (nicht bei `log:false`, Laenge > 500 oder `looksSecret`) in `rt_log`; alle 500 Aufrufe Log auf die letzten 20000 Zeilen kuerzen.
`getMemory(id|Praefix)`: eindeutiger Treffer oder `null`; steht die ID in den `hits` eines `rt_log`-Eintrags der letzten 10 Min -> `rt_feedback('drill')` + `addGold(q, id, 'feedback')`.
`split` fuer Gold: stabiler Hash der Frage (~20 % 'hold').

## evaluate / genGold
`evaluate`: Gold nach Frage gruppieren, je Frage `search` (k=5), MRR (1/Rang des ersten relevanten), hit@k, Leer-Quote, p50 in us, mittlere JSON-Zeichen. `genGold(n)`: zufaellige Erinnerung -> 3 aufeinanderfolgende Inhaltswoerter als Frage, `src='self-fragment'` (misst Ranking/Skalierung, NICHT Paraphrase-Recall — im Code kommentieren).

## improve() — begrenzter Selbstverbesserungs-Durchlauf
Nur wenn `force` oder letzter Lauf > 6 h her (`meta rt_improve_ts` zuerst setzen = Sperre). Schritte, jeder mit Zeitbudget `budgetMs` (Default 400):
1. Index-Integritaet: `COUNT(rt_fts) != COUNT(durable_memory)` -> neu aufbauen. 2. Wartung: bei >10 % Wachstum `INSERT INTO rt_fts(rt_fts) VALUES('optimize')`, `PRAGMA optimize`; bei Verdopplung `ANALYZE`.
3. Gold < `minGold`(8) -> `genGold(40)`. 4. Reformulierungen minen (Cursor `meta rt_mine_cursor`): zwei Abrufe desselben `asker` <= 180 s, erster mit `n==0` oder `top<0.5`, zweiter `n>0`, Frage verschieden:
   Terme nur in Frage 1 (A, max 3) x Terme nur in Frage 2 (B, max 3) -> `rt_alias` candidate, `n` hochzaehlen. 5. Kandidat mit `n >= minAliasN`(2): mit `evaluate(extraAlias)` gegen Basis; aktiv nur wenn `mrr` nicht sinkt und Leer-Quote nicht steigt, sonst 'rejected'; Versuch in `rt_eval`.
6. Parameter: eine Koordinaten-Runde ueber TUNE (je +/- step), nur wenn Gold(train) >= minGold: annehmen nur bei `train.mrr > alt + 0.01`, `hold.mrr >= alt` (wenn hold.n >= 3) und `p50 <= max(1.3*alt, alt+200us)`; Annahme schreibt neue `rt_param_hist`-Version. Basiswerte (train/hold) jedes Laufs in `rt_eval`.
`maybeImprove(db)`: nur wenn seit dem letzten Lauf >= 50 neue `rt_log`-Zeilen; Fehler schlucken (null).

## Abnahme (Messwerte, die das Skript prueft)
Funktion: Trigger-Sync neuer Eintraege, Top-1-Treffer bei woertlichen Fragen, Fallback/Kill-Schalter, Geheimnis nicht geloggt, `rtUninstall` laesst `durable_memory` unberuehrt,
Alias-Lernen aus Reformulierung (simuliert) aendert Ergebnis, `rollbackParams`. Leistung (Synthetik, nur Skalierung): p50 @10k <= 9 ms, p50 @100k <= 40 ms, Zeichen je Abfrage <= 50 % des alten `recall()`, Top-1 ⊂ altes Top-3 bei >= 80 % der Abfragen mit altem Treffer.

## Abnahmeskript `grid/retrieval.check.mjs` (ebenfalls zu schreiben; Ausgabe `RT_CHECK_OK ...` bei Erfolg, sonst `RT_CHECK_FAIL` + Liste, Exit 1)
Pro Schritt ein `ok(bedingung, meldung)`. DB je Schritt-Gruppe frisch: `U.openDb({env:{...process.env, MG_DATA_DIR: <mkdtemp>}})` (legt DB aus schema_empty.sql an), `U.addMemory` zum Befuellen.
Funktion (kleine DB mit 3 Erinnerungen A "Ich bin Machine God ..." (provenance seed:true), B "Fehler ... zuerst benenne ...", C "unified.db ... GRID ..."):
1. `ensureRetrieval` zweimal true. 2. Danach neue Erinnerung D (Kolibris) hinzufuegen: `search(db,"Kolibris")[0].id===D` (Trigger). 3. Woertliche Fragen: "Fehler zuerst benennen"->B, "unified.db GRID teilen"->C.
4. "xyzzyqq" -> leer. 5. `recallFast(db,"Fehler",{asker:"t"})` loggt genau 1 Zeile in rt_log; Frage "token: abcdefgh12345678secret" loggt nichts. 6. `getMemory(db, B.slice(0,8)).memory_id===B` und rt_gold hat danach >= 1 Zeile.
7. `retrievalEnabled(db,{MG_RETRIEVAL:"legacy"})` false, `retrievalEnabled(db,{})` true.
8. Alias-Lernen: 2x je Asker "s0","s1": `recallFast("wer bist du")` dann `recallFast("wer ich bin")`; vorher `search("wer bist du")[0]?.id !== A`; `improve(db,{force:true}).ran` true; danach `search("wer bist du")[0].id === A`; rt_eval >= 2 Zeilen.
9. `rollbackParams(db)===0 && paramVersion(db)===0`. 10. `rtUninstall`: Zeilenzahl durable_memory gleich, altes `U.recall(db,"Kolibris").length===1`.
Skalierung (Synthetik mit deterministischem Zufall; Text = 12-25 Woerter, 50 % aus 14 Alltagswoertern, 50 % Langschwanz-Tokens "w"+base36+"x"; Frage = Langschwanz-Token + Alltagswort; 24 Fragen):
11. 10000 Zeilen BEVOR ensureRetrieval (testet Erstbefuellung): p50 `recallFast(...,{log:false})` <= 9 ms; Summe JSON-Zeichen `search` <= 50 % von `U.recall(db,q,{k:5})` derselben Fragen; fuer Fragen mit altem Treffer liegt Top-1 des neuen in den Top-3 des alten bei >= 80 %.
12. Danach auf 100000 Zeilen auffuellen (Trigger-Pfad), neue 24 Fragen: p50 <= 40 ms. Abschlusszeile `RT_CHECK_OK p50@10k=..ms p50@100k=..ms chars=..x-of-legacy agree=a/b`.
