const assert = require("assert");
const { createStore } = require("./store.js");

function createFakeStorage() {
  const store = new Map();
  return {
    getItem: key => store.get(key) || null,
    setItem: (key, value) => store.set(key, value),
    removeItem: key => store.delete(key)
  };
}

function createQuotaStorage() {
  const store = new Map();
  return {
    getItem: key => store.get(key) || null,
    setItem: () => { throw new Error("QuotaExceededError"); },
    removeItem: key => store.delete(key)
  };
}

function runTests() {
  const storage = createFakeStorage();
  const store = createStore(storage, "test.key");

  store.clearAll();
  assert.strictEqual(store.list().length, 0, "clearAll: empty list");
  assert.strictEqual(store.getActive(), null, "clearAll: no active");

  const s1 = store.create();
  assert(s1.id.startsWith("s-"), "create: id format");
  assert.strictEqual(s1.title, "New session", "create: default title");
  assert.strictEqual(s1.job, null, "create: job null");
  assert.deepStrictEqual(s1.msgs, [], "create: empty msgs");

  const s2 = store.create();
  const s3 = store.create();
  assert.strictEqual(store.list().length, 3, "create: three sessions");
  assert.strictEqual(store.list()[0].id, s3.id, "list: sorted by updated desc (newest first)");
  assert.strictEqual(store.getActive().id, s3.id, "getActive: returns last created");

  const s1copy = store.get(s1.id);
  assert.strictEqual(s1copy.id, s1.id, "get: returns session");
  assert.strictEqual(s1copy.title, "New session", "get: title");
  assert.deepStrictEqual(s1copy.msgs, [], "get: empty msgs copy");
  assert.strictEqual(store.get("nonexistent"), null, "get: nonexistent returns null");

  store.setActive(s1.id);
  assert.strictEqual(store.getActive().id, s1.id, "setActive: switches active");
  store.setActive("nonexistent");
  assert.strictEqual(store.getActive().id, s1.id, "setActive: ignores invalid id");

  store.rename(s1.id, "  Hello World  ");
  assert.strictEqual(store.get(s1.id).title, "Hello World", "rename: trims");
  store.rename(s1.id, "");
  assert.strictEqual(store.get(s1.id).title, "Hello World", "rename: ignores empty");
  store.rename(s1.id, "x".repeat(81));
  assert.strictEqual(store.get(s1.id).title, "Hello World", "rename: ignores >80");
  store.rename("nonexistent", "test");
  assert.strictEqual(store.get(s1.id).title, "Hello World", "rename: ignores missing id");

  const s4 = store.create();
  store.addMsg(s4.id, { role: "user", text: "First message" });
  const afterAdd = store.get(s4.id);
  assert.strictEqual(afterAdd.msgs.length, 1, "addMsg: adds message");
  assert.strictEqual(afterAdd.msgs[0].role, "user", "addMsg: role");
  assert.strictEqual(afterAdd.msgs[0].text, "First message", "addMsg: text");
  assert(afterAdd.msgs[0].ts > 0, "addMsg: has timestamp");
  assert.strictEqual(afterAdd.title, "First message", "addMsg: renames New session from user msg");
  assert.strictEqual(afterAdd.updated, afterAdd.msgs[0].ts, "addMsg: updates session updated");

  store.addMsg(s4.id, { role: "assistant", text: "Reply" });
  assert.strictEqual(store.get(s4.id).msgs.length, 2, "addMsg: second message");

  store.appendToLast(s4.id, " continued");
  const afterAppend = store.get(s4.id);
  assert.strictEqual(afterAppend.msgs.length, 2, "appendToLast: doesn't add new msg");
  assert.strictEqual(afterAppend.msgs[1].text, "Reply continued", "appendToLast: appends to assistant");

  store.appendToLast(s4.id, " new");
  assert.strictEqual(store.get(s4.id).msgs.length, 2, "appendToLast: appends again to assistant");
  assert.strictEqual(store.get(s4.id).msgs[1].text, "Reply continued new", "appendToLast: appends again");

  store.addMsg(s4.id, { role: "user", text: "User msg" });
  store.appendToLast(s4.id, "after user");
  assert.strictEqual(store.get(s4.id).msgs.length, 4, "appendToLast: creates new after user msg");
  assert.strictEqual(store.get(s4.id).msgs[3].role, "assistant", "appendToLast: new msg is assistant");
  assert.strictEqual(store.get(s4.id).msgs[3].text, "after user", "appendToLast: text correct");

  store.setJob(s1.id, "job-123");
  assert.strictEqual(store.get(s1.id).job, "job-123", "setJob: sets job");
  store.setJob(s1.id, null);
  assert.strictEqual(store.get(s1.id).job, null, "setJob: clears job");

  store.addMsg(s2.id, { role: "user", text: "searchable content" });
  store.addMsg(s3.id, { role: "user", text: "other" });
  const results = store.search("searchable");
  assert.strictEqual(results.length, 1, "search: finds by message text");
  assert.strictEqual(results[0].id, s2.id, "search: correct session");

  const titleResults = store.search("Hello");
  assert.strictEqual(titleResults.length, 1, "search: finds by title");
  assert.strictEqual(titleResults[0].id, s1.id, "search: correct by title");

  assert.strictEqual(store.search("").length, 4, "search: empty returns all");
  assert.strictEqual(store.search("nomatch").length, 0, "search: no match returns empty");

  store.remove(s2.id);
  assert.strictEqual(store.list().length, 3, "remove: removes session");
  assert.strictEqual(store.get(s2.id), null, "remove: session gone");
  assert.strictEqual(store.getActive().id, s4.id, "remove: active unchanged");

  store.setActive(s3.id);
  store.remove(s3.id);
  assert.strictEqual(store.getActive().id, s4.id, "remove: active becomes newest remaining");

  store.clearAll();
  assert.strictEqual(store.list().length, 0, "clearAll: removes all");

  const corruptStorage = {
    getItem: () => "not json",
    setItem: () => {},
    removeItem: () => {}
  };
  const corruptStore = createStore(corruptStorage, "corrupt");
  corruptStore.clearAll();
  const c1 = corruptStore.create();
  assert.strictEqual(c1.title, "New session", "corrupt JSON: starts fresh");

  const wrongVersionStorage = {
    getItem: () => JSON.stringify({ v: 2, active: null, sessions: [] }),
    setItem: () => {},
    removeItem: () => {}
  };
  const wrongVersionStore = createStore(wrongVersionStorage, "wrong");
  wrongVersionStore.clearAll();
  const w1 = wrongVersionStore.create();
  assert.strictEqual(w1.title, "New session", "wrong version: starts fresh");

  const quotaStorage = createQuotaStorage();
  const quotaStore = createStore(quotaStorage, "quota");
  quotaStore.clearAll();
  const q1 = quotaStore.create();
  quotaStore.addMsg(q1.id, { role: "user", text: "test" });
  const q1after = quotaStore.get(q1.id);
  assert.strictEqual(q1after.msgs.length, 1, "quota error: still works in memory");
  assert.strictEqual(q1after.msgs[0].text, "test", "quota error: data intact");

  const longText = "x".repeat(250000);
  quotaStore.addMsg(q1.id, { role: "user", text: longText });
  assert.strictEqual(quotaStore.get(q1.id).msgs[quotaStore.get(q1.id).msgs.length - 1].text.length, 200000, "max text length: cuts at 200000");

  for (let i = 0; i < 205; i++) {
    quotaStore.create();
  }
  assert.strictEqual(quotaStore.list().length, 200, "max sessions: keeps 200");

  const msgLimitStore = createStore(createFakeStorage(), "msglimit");
  msgLimitStore.clearAll();
  const ml = msgLimitStore.create();
  for (let i = 0; i < 505; i++) {
    msgLimitStore.addMsg(ml.id, { role: "user", text: "msg" + i });
  }
  assert.strictEqual(msgLimitStore.get(ml.id).msgs.length, 500, "max messages per session: keeps 500");

  const rs = createStore(createFakeStorage(), "restore.key");
  const r1 = rs.create();
  rs.addMsg(r1.id, { role: "user", text: "hello" });
  rs.setJob(r1.id, "job1");
  const snap = rs.get(r1.id);
  rs.remove(r1.id);
  assert.strictEqual(rs.get(r1.id), null, "restore: removed");
  assert.strictEqual(rs.restore(snap), true, "restore: ok");
  assert.strictEqual(rs.get(r1.id).msgs.length, 1, "restore: msgs back");
  assert.strictEqual(rs.get(r1.id).job, null, "restore: job dropped");
  assert.strictEqual(rs.getActive().id, r1.id, "restore: active");
  assert.strictEqual(rs.restore(snap), false, "restore: duplicate id refused");
  assert.strictEqual(rs.restore({ id: 1 }), false, "restore: garbage refused");

  console.log("STORE_TESTS_OK");
}

runTests();