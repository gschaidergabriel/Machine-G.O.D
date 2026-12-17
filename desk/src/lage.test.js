'use strict';
const test = require('node:test');
const assert = require('node:assert');
const L = require('./lage.js');
const C = require('./conn.js');

const organs = { sehen: { status: 'ok', detail: 'GEHEIMER ROHTEXT' }, hoeren: { status: 'ok' }, koerper: { status: 'neu', detail: null } };
const okulus = { bilanz: { n: 608, bestaetigt: 465 }, line: 'ROHZEILE mit Nachricht', line_age_s: 26.5, entlastung: { gesehen: 509, gedacht: 411, gewoehnt: 8 }, organs, gate_on: true };
const auth = { mode: 'auto', effective: 'omni', key_present: true, omnibrain_ok: true };

test('Okulus: gesund = ok, Rohzeile und Detail tauchen nie auf', () => {
  const t = L.tiles.okulus(okulus, { off: false, llm: true }, { turns: 2, ausgegeben: 1, unterdrueckt: 2, fehler: 0, aus: false });
  assert.equal(t.level, 'ok');
  const s = JSON.stringify(t);
  assert.ok(!/ROHZEILE|GEHEIMER/.test(s));
  assert.match(t.rows.map(r => r.join(' ')).join('\n'), /Organe ok 3 von 3/);
});
test('Okulus: alte Lagezeile, auffaelliges Organ, Vorfilter aus = gelb', () => {
  assert.equal(L.tiles.okulus(Object.assign({}, okulus, { line_age_s: 900 })).level, 'warn');
  assert.equal(L.tiles.okulus(Object.assign({}, okulus, { organs: { sehen: { status: 'fehler' } } })).level, 'warn');
  assert.equal(L.tiles.okulus(okulus, { off: false, llm: true }, { aus: true }).level, 'warn');
});
test('Fehlerantworten: Verbindung = grau, 404 = grau, sonstiger Fehler = rot', () => {
  assert.equal(L.tiles.retina({ error: 'x', kind: 'net' }).level, 'off');
  assert.equal(L.tiles.retina({ error: 'not found', status: 404 }).level, 'off');
  assert.equal(L.tiles.retina({ error: 'kaputt', status: 500 }).level, 'bad');
  assert.equal(L.tiles.retina(null).level, 'off');
});
test('Retina: Freigabe und RAM-Zeilen', () => {
  const dev = (n, a) => ({ id: 'x', name: n, approved: a, enabled: true, opts: { token: 'GEHEIM' } });
  assert.equal(L.tiles.retina({ devices: [dev('a', true)], status: { lines_in_ram: 5 } }).level, 'ok');
  assert.equal(L.tiles.retina({ devices: [dev('a', false)], status: { lines_in_ram: 5 } }).level, 'warn');
  assert.equal(L.tiles.retina({ devices: [dev('a', true)], status: { lines_in_ram: 0 } }).level, 'warn');
  assert.ok(!JSON.stringify(L.tiles.retina({ devices: [dev('a', true)], status: {} })).includes('GEHEIM'));
});
test('Kanaele: Ausfall Mail/WA rot, nur Phone gelb, Boeses wird bereinigt', () => {
  const c = z => ({ z, neu: '0', alter: 'alt', fehler: '0', ausfall: false });
  const base = () => ({ kanaele: { mail: c('verbunden'), wa: c('verbunden'), phone: c('verbunden') }, gesehen_s: { mail: 5, wa: 5, phone: 5 } });
  assert.equal(L.tiles.kanaele(base()).level, 'ok');
  let d = base(); d.kanaele.phone.ausfall = true; assert.equal(L.tiles.kanaele(d).level, 'warn');
  d = base(); d.kanaele.wa.ausfall = true; assert.equal(L.tiles.kanaele(d).level, 'bad');
  d = base(); d.kanaele.mail.z = '<img src=x onerror=alert(1)>Betreff: Geheim'; const s = JSON.stringify(L.tiles.kanaele(d));
  assert.ok(!/[<>]/.test(s)); assert.ok(!/Betreff/.test(s));
  d = base(); d.gesehen_s.mail = 4000; assert.equal(L.tiles.kanaele(d).level, 'warn');
  assert.equal(L.tiles.kanaele({ off: true }).level, 'off');
});
test('Inhalt: Budget, Schalter, Modell; letzte Nachrichten erscheinen nie', () => {
  const d = { schalter: { global: true, mail: true, wa: true, phone: true }, budget: { aufrufe_h: 1, zeichen_h: 10, grenzen: { aufrufe_h: 12, zeichen_h: 12000 } }, letzte: [{ was: 'PRIVATER TEXT', alias: 'a-123456' }], zaehler: { 'gewoehnt:newsletter': 2 }, offen: 0, modell: true };
  const t = L.tiles.inhalt(d);
  assert.equal(t.level, 'ok'); assert.ok(!/PRIVATER|a-123456/.test(JSON.stringify(t)));
  assert.equal(L.tiles.inhalt(Object.assign({}, d, { modell: false })).level, 'warn');
  assert.equal(L.tiles.inhalt(Object.assign({}, d, { schalter: { global: false } })).level, 'off');
  assert.equal(L.tiles.inhalt(Object.assign({}, d, { budget: { aufrufe_h: 11, zeichen_h: 0, grenzen: { aufrufe_h: 12 } } })).level, 'warn');
});
test('Kameras: Zustand, Alter, kein Dienst', () => {
  const cam = (ort, st, alter) => ({ ort, aktiv: true, status: st, bewegung: 0, objekte: 0, nacht: false, alter_s: alter, ref: 'kamera-31', url: 'rtsp://u:p@x' });
  let t = L.tiles.kameras({ ok: true, state_alter_s: 3, kameras: [cam('Tor', 'ok', 1), cam('Garten', 'ok', 2)] });
  assert.equal(t.level, 'ok'); assert.ok(!/kamera-31|rtsp/.test(JSON.stringify(t)));
  assert.equal(L.tiles.kameras({ ok: true, state_alter_s: 3, kameras: [cam('Tor', 'keine bilder', null)] }).level, 'warn');
  assert.equal(L.tiles.kameras({ ok: true, state_alter_s: 999, kameras: [cam('Tor', 'ok', 1)] }).level, 'bad');
  assert.equal(L.tiles.kameras({ ok: false, kameras: [] }).level, 'off');
  assert.equal(L.tiles.kameras({ error: 'not found', status: 404 }).level, 'off');
});
test('Router: Stufen, Sperre, Ersparnis; nicht erreichbar = grau', () => {
  const st = { totals: { n: 4, saved_usd_est: 0.4567 }, by_stage: { omnipool: { served: 3, fail: 0, skipped: 1 }, codex: { served: 1, fail: 0, skipped: 0 } }, breakers: { omnipool: { open: false }, codex: { open: false } }, chain: ['omnipool', 'codex', 'claude'] };
  let t = L.tiles.router(st); assert.equal(t.level, 'ok'); assert.match(JSON.stringify(t.rows), /0\.46 USD/);
  const b = JSON.parse(JSON.stringify(st)); b.breakers.codex = { open: true, reopens_in_s: 300 };
  assert.equal(L.tiles.router(b).level, 'warn');
  assert.equal(L.tiles.router({ error: 'x', kind: 'net' }).level, 'off');
});
test('ChatGPT-Adapter: nur oeffentliche Zahlen, Token/Fehlertexte nie', () => {
  const d = { ok: true, off: false, transport: 'chain', runner_alive: true, mode: 'chat-only', budget_left: { hour: 18, day: 117 }, fallback_used: 0, token: 'SECRET', ways: { codex: { alive: true, ok: 1, fail: 0, last_error: 'SECRET-FEHLER' } } };
  const t = L.tiles.chatgpt(d); assert.equal(t.level, 'ok'); assert.ok(!/SECRET/.test(JSON.stringify(t)));
  assert.equal(L.tiles.chatgpt(Object.assign({}, d, { runner_alive: false })).level, 'warn');
  assert.equal(L.tiles.chatgpt(Object.assign({}, d, { budget_left: { hour: 0, day: 5 } })).level, 'warn');
  assert.equal(L.tiles.chatgpt(Object.assign({}, d, { off: true })).level, 'off');
  assert.equal(L.tiles.chatgpt({ error: 'x', kind: 'net' }).level, 'off');
});
test('Omni-Brain und DB', () => {
  assert.equal(L.tiles.brain(auth).level, 'ok');
  assert.equal(L.tiles.brain(Object.assign({}, auth, { omnibrain_ok: false })).level, 'bad');
  assert.equal(L.tiles.brain({ mode: 'auto', effective: 'sub', key_present: false }).level, 'ok');
  const db = L.tiles.db({ path: '/home/mg/geheim.db', bytes: 10354688, exists: true });
  assert.equal(db.level, 'ok'); assert.ok(!/geheim|\/home/.test(JSON.stringify(db)));
  assert.equal(L.tiles.db({ exists: false, bytes: 0 }).level, 'bad');
});
test('buildTiles: ohne Daten 9 graue Kacheln, nie ein Wurf; overall ignoriert grau', () => {
  const t = L.buildTiles({});
  assert.equal(t.length, 9); t.forEach(x => assert.ok(['off', 'bad'].includes(x.level)));
  const o = L.overall([{ level: 'ok' }, { level: 'off' }, { level: 'warn' }]);
  assert.equal(o.level, 'warn'); assert.equal(o.counts.off, 1);
  assert.equal(L.overall([{ level: 'off' }]).level, 'ok');
  assert.doesNotThrow(() => L.buildTiles({ okulus: 5, devices: 'x', kanaele: [], route: { by_stage: null }, kamera: { kameras: 'zz' } }));
});

test('conn.humanError: Menschentexte, kein HTML, kein Absturz', () => {
  assert.match(C.humanError('', 0, 'net'), /Desk-Server/);
  assert.match(C.humanError('', 0, 'timeout'), /Zeitüberschreitung/);
  assert.match(C.humanError('Connection failed: Bridge did not complete initialization', 500), /VM startet/);
  assert.match(C.humanError('{"error": "Machine God GUI not reachable on port 8861: ConnectionRefusedError"}', 502), /VM antwortet nicht/);
  assert.match(C.humanError('forbidden', 403), /Zugriff abgelehnt/);
  assert.match(C.humanError('x', 401), /Zugriff abgelehnt/);
  assert.match(C.humanError('Not Found', 404), /noch nicht/);
  assert.match(C.humanError('', 429), /Zu viele/);
  assert.match(C.humanError('', 500), /Serverfehler/);
  assert.ok(!/<script>/.test(C.humanError('<script>alert(1)</script>boom', 400)));
  assert.equal(C.humanError(undefined, undefined), 'Unbekannter Fehler.');
});
test('conn.nextDelay: Takt, dann Backoff bis 15 s', () => {
  assert.equal(C.nextDelay(0), 5000); assert.equal(C.nextDelay(0, 7000), 7000);
  assert.deepEqual([1, 2, 3, 4, 5, 6, 50].map(n => C.nextDelay(n)), [1500, 3000, 6000, 12000, 15000, 15000, 15000]);
});
test('conn.summarize / guiState: vier Zustaende + Omni-Brain', () => {
  assert.equal(C.summarize({ desk: false }).label, 'Desk-Server aus');
  assert.equal(C.summarize({ desk: true, gui: 'aus' }).label, 'VM aus');
  assert.equal(C.summarize({ desk: true, gui: 'startet' }).label, 'VM startet');
  assert.equal(C.summarize({ desk: true, gui: 'bereit', auth }).label, 'bereit');
  assert.equal(C.summarize({ desk: true, gui: 'bereit', auth: Object.assign({}, auth, { omnibrain_ok: false }) }).label, 'Omni-Brain getrennt');
  assert.equal(C.summarize({ desk: true, gui: 'bereit', auth: { error: 'Bridge did not complete initialization' } }).key, 'startet');
  assert.equal(C.summarize(null).key, 'pruefe');
  assert.equal(C.summarize({ desk: false }).cmd, 'mgd open');
  assert.equal(C.summarize({ desk: true, gui: 'aus' }).cmd, 'mgd up');
  assert.equal(C.guiState({ tcp: false }), 'aus'); assert.equal(C.guiState({ tcp: true, http: 0 }), 'startet');
  assert.equal(C.guiState({ tcp: true, http: 503 }), 'startet'); assert.equal(C.guiState({ tcp: true, http: 200 }), 'bereit'); assert.equal(C.guiState(null), 'aus');
});
