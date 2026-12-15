const assert = require('assert');
const P = require('./palette.js');

// ---- scoring tiers ----
const sc = (q, t) => P.scoreText(q, t);
assert(sc('chat', 'chat') > sc('chat', 'chat neu'), 'exact beats prefix');
assert(sc('ch', 'chat neu') > sc('ch', 'neuer chat'), 'prefix beats word-prefix');
assert(sc('ch', 'neuer chat') > sc('ha', 'neuer chat'), 'word-prefix beats inner substring');
assert(sc('ha', 'neuer chat') > sc('nct', 'neuer chat'), 'substring beats subsequence');
assert(sc('nct', 'neuer chat') > 0, 'subsequence matches');
assert.strictEqual(sc('xyz', 'neuer chat'), -1, 'no match = -1');
assert.strictEqual(sc('', 'anything'), 0, 'empty query = 0');
assert(sc('neu ch', 'Neuer Chat') > 0, 'multi-word AND matches');
assert.strictEqual(sc('neu zzz', 'Neuer Chat'), -1, 'multi-word AND fails when one term misses');
assert(sc('nc', 'new chat') > sc('nc', 'unicorn'), 'word-start subsequence beats scattered subsequence');
assert(sc('NEU', 'neuer chat') > 0, 'case-insensitive');

// ---- rank ----
const items = [
  { id: 'a', label: 'Design wechseln' },
  { id: 'b', label: 'Neuer Chat' },
  { id: 'c', label: 'Neuer Plan' },
  { id: 'd', label: 'Sitzung loeschen', keywords: 'delete remove' },
  { id: 'e', label: 'Chat exportieren' },
];
const ids = (q, rec) => P.rank(q, items, rec).map(i => i.id);
assert.deepStrictEqual(ids('neuer', []), ['b', 'c'], 'prefix matches only, stable order');
assert.deepStrictEqual(ids('neuer', ['c']), ['c', 'b'], 'recency boost reorders equal tiers');
assert.deepStrictEqual(ids('chat', []).slice(0, 2), ['e', 'b'], 'prefix (Chat exportieren) before word-prefix (Neuer Chat)');
assert.deepStrictEqual(ids('delete', []), ['d'], 'keywords are searched');
assert.deepStrictEqual(ids('', ['e', 'a']), ['e', 'a', 'b', 'c', 'd'], 'empty query: recent first (by recency), rest in order');
assert.deepStrictEqual(ids('qqq', ['a']), [], 'no match = empty');
assert.deepStrictEqual(P.rank('neuer', [{ id: 'x', label: 'Neuer A', boost: 0 }, { id: 'y', label: 'Neuer B', boost: 50 }], []).map(i => i.id), ['y', 'x'], 'boost field');
// recency never resurrects a non-match
assert.deepStrictEqual(ids('delete', ['a']), ['d'], 'recent non-match stays out');
assert.strictEqual(P.rank('x', [], []).length, 0, 'empty items');

// ---- banner timer with fake clock ----
function fakeClock() {
  let now = 0, next = 1; const timers = new Map();
  return {
    setTimeout(fn, ms) { const id = next++; timers.set(id, { at: now + ms, fn }); return id; },
    clearTimeout(id) { timers.delete(id); },
    tick(ms) { const end = now + ms; for (;;) { let best = null; for (const [id, t] of timers) if (t.at <= end && (!best || t.at < best[1].at)) best = [id, t]; if (!best) break; timers.delete(best[0]); now = best[1].at; best[1].fn(); } now = end; },
    pending() { return timers.size; },
  };
}
{
  const clk = fakeClock(), log = [];
  const b = P.createBannerTimer({ ms: 30000, setTimeout: clk.setTimeout, clearTimeout: clk.clearTimeout, onChange: (s, why) => log.push(s + ':' + why) });
  assert.strictEqual(b.state(), 'expanded');
  b.start(); assert(b.armed(), 'armed after start');
  clk.tick(29999); assert.strictEqual(b.state(), 'expanded', 'still expanded at 29.999 s');
  clk.tick(1); assert.strictEqual(b.state(), 'collapsed', 'collapsed at 30 s');
  assert.deepStrictEqual(log, ['collapsed:timer']);
  clk.tick(120000); assert.strictEqual(b.state(), 'collapsed', 'never reappears by itself');
  b.toggle(); assert.strictEqual(b.state(), 'expanded', 'emblem click re-expands');
  assert(b.armed(), 're-expanded banner re-arms the timer');
  clk.tick(30000); assert.strictEqual(b.state(), 'collapsed', 'collapses again after 30 s');
  b.toggle(); b.userMessage(); assert.strictEqual(b.state(), 'collapsed', 'first user message collapses at once');
  assert.strictEqual(clk.pending(), 0, 'no timer left after collapse');
  b.userMessage(); assert.strictEqual(log.filter(x => x === 'collapsed:message').length, 1, 'second message does not fire again');
  // message before the timer: timer is cancelled
  const clk2 = fakeClock(), b2 = P.createBannerTimer({ ms: 30000, setTimeout: clk2.setTimeout, clearTimeout: clk2.clearTimeout });
  b2.start(); clk2.tick(5000); b2.userMessage(); assert.strictEqual(clk2.pending(), 0, 'message cancels timer');
  // toggle while expanded collapses
  const b3 = P.createBannerTimer({ setTimeout: clk2.setTimeout, clearTimeout: clk2.clearTimeout }); b3.start(); b3.toggle();
  assert.strictEqual(b3.state(), 'collapsed', 'click on expanded collapses'); assert.strictEqual(clk2.pending(), 0);
}

// ---- status chip ----
assert.strictEqual(P.statusKind({ auth: null, busy: false }), 'conn');
assert.strictEqual(P.statusKind({ auth: { error: 'x' }, busy: true }), 'offline');
assert.strictEqual(P.statusKind({ auth: { effective: 'omni', omnibrain_ok: false } }), 'offline');
assert.strictEqual(P.statusKind({ auth: { effective: 'omni', omnibrain_ok: true }, busy: true }), 'think');
assert.strictEqual(P.statusKind({ auth: { effective: 'sub' }, busy: false }), 'online');
assert.strictEqual(P.statusKind({ auth: { effective: 'sub' }, busy: true, fails: 2 }), 'offline', 'poll failing = offline');

// ---- shortcuts ----
const ev = o => Object.assign({ key: '', code: '', ctrlKey: false, metaKey: false, altKey: false, shiftKey: false }, o);
assert.strictEqual(P.matchShortcut(ev({ key: 'k', ctrlKey: true }), true), 'palette', 'Ctrl+K works while typing');
assert.strictEqual(P.matchShortcut(ev({ key: 'K', metaKey: true }), false), 'palette', 'Cmd+K');
assert.strictEqual(P.matchShortcut(ev({ key: '/' }), false), 'focus-composer');
assert.strictEqual(P.matchShortcut(ev({ key: '/' }), true), null, '/ ignored while typing');
assert.strictEqual(P.matchShortcut(ev({ key: '?', shiftKey: true }), false), 'sheet');
assert.strictEqual(P.matchShortcut(ev({ key: '?' }), true), null);
assert.strictEqual(P.matchShortcut(ev({ code: 'Digit3', key: '3', altKey: true }), true), 'rail:3');
assert.strictEqual(P.matchShortcut(ev({ code: 'Digit8', key: '8', altKey: true }), true), null, 'Alt+8 unused');
assert.strictEqual(P.matchShortcut(ev({ key: 'Enter', ctrlKey: true }), true), 'send');
assert.strictEqual(P.matchShortcut(ev({ key: 'Escape' }), true), 'escape');
assert.strictEqual(P.matchShortcut(ev({ key: 'a' }), false), null);

console.log('PALETTE_TESTS_OK');
