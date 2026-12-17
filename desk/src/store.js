function createStore(storage, key) {
  const STORAGE_KEY = key || "mgdesk.v1";
  const MAX_SESSIONS = 200;
  const MAX_MESSAGES = 500;
  const MAX_TEXT_LENGTH = 200000;

  let data = { v: 1, active: null, sessions: [] };
  let memoryOnly = false;
  let lastTs = 0;

  function uniqueTs() {
    const now = Date.now();
    if (now <= lastTs) lastTs = lastTs + 1;
    else lastTs = now;
    return lastTs;
  }

  function load() {
    if (memoryOnly) return;
    try {
      const raw = storage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && parsed.v === 1 && Array.isArray(parsed.sessions)) {
          data = parsed;
        }
      }
    } catch {
      data = { v: 1, active: null, sessions: [] };
    }
  }

  function save() {
    if (memoryOnly) return;
    try {
      storage.setItem(STORAGE_KEY, JSON.stringify(data));
    } catch {
      memoryOnly = true;
    }
  }

  function trimSessions() {
    if (data.sessions.length > MAX_SESSIONS) {
      data.sessions = data.sessions.slice(-MAX_SESSIONS);
      if (data.active) {
        const exists = data.sessions.some(s => s.id === data.active);
        if (!exists) {
          data.active = data.sessions.length ? data.sessions[data.sessions.length - 1].id : null;
        }
      }
    }
  }

  function trimMessages(session) {
    if (session.msgs.length > MAX_MESSAGES) {
      session.msgs = session.msgs.slice(-MAX_MESSAGES);
    }
  }

  function cutText(text) {
    return text.length > MAX_TEXT_LENGTH ? text.slice(0, MAX_TEXT_LENGTH) : text;
  }

  function now() {
    return uniqueTs();
  }

  function genId() {
    return "s-" + now().toString(36) + Math.random().toString(36).slice(2, 5);
  }

  function sortSessions() {
    return [...data.sessions].sort((a, b) => b.updated - a.updated);
  }

  load();

  return {
    list() {
      return sortSessions().map(s => ({ ...s, msgs: [...s.msgs] }));
    },
    get(id) {
      const s = data.sessions.find(s => s.id === id);
      return s ? { ...s, msgs: [...s.msgs] } : null;
    },
    create() {
      const ts = now();
      const session = {
        id: genId(),
        title: "New session",
        created: ts,
        updated: ts,
        job: null,
        msgs: []
      };
      data.sessions.push(session);
      data.active = session.id;
      trimSessions();
      save();
      return { ...session, msgs: [] };
    },
    setActive(id) {
      const exists = data.sessions.some(s => s.id === id);
      if (exists) {
        data.active = id;
        save();
      }
    },
    getActive() {
      if (!data.active) return null;
      return this.get(data.active);
    },
    rename(id, title) {
      const t = (title || "").trim();
      if (t.length < 1 || t.length > 80) return;
      const s = data.sessions.find(s => s.id === id);
      if (s) {
        s.title = t;
        s.updated = now();
        save();
      }
    },
    remove(id) {
      const idx = data.sessions.findIndex(s => s.id === id);
      if (idx === -1) return;
      const wasActive = data.active === id;
      data.sessions.splice(idx, 1);
      if (wasActive) {
        data.active = data.sessions.length ? data.sessions[data.sessions.length - 1].id : null;
      }
      save();
    },
    addMsg(id, { role, text }) {
      const s = data.sessions.find(s => s.id === id);
      if (!s) return;
      const ts = now();
      const msg = {
        role,
        text: cutText(text),
        ts
      };
      s.msgs.push(msg);
      s.updated = ts;
      trimMessages(s);
      if (s.title === "New session" && role === "user") {
        const firstLine = text.split("\n")[0].trim();
        s.title = firstLine.slice(0, 40);
      }
      save();
    },
    appendToLast(id, text) {
      const s = data.sessions.find(s => s.id === id);
      if (!s) return;
      const ts = now();
      if (s.msgs.length && s.msgs[s.msgs.length - 1].role === "assistant") {
        s.msgs[s.msgs.length - 1].text = cutText(s.msgs[s.msgs.length - 1].text + text);
      } else {
        s.msgs.push({ role: "assistant", text: cutText(text), ts });
      }
      s.updated = ts;
      trimMessages(s);
      save();
    },
    setJob(id, jobIdOrNull) {
      const s = data.sessions.find(s => s.id === id);
      if (s) {
        s.job = jobIdOrNull;
        s.updated = now();
        save();
      }
    },
    search(q) {
      const query = (q || "").toLowerCase();
      if (!query) return this.list();
      return sortSessions().filter(s =>
        s.title.toLowerCase().includes(query) ||
        s.msgs.some(m => m.text.toLowerCase().includes(query))
      ).map(s => ({ ...s, msgs: [...s.msgs] }));
    },
    restore(snap) {
      // undo of remove(): re-inserts a session snapshot (same shape as get()); job is dropped
      if (!snap || typeof snap.id !== "string" || !Array.isArray(snap.msgs)) return false;
      if (data.sessions.some(s => s.id === snap.id)) return false;
      data.sessions.push({ ...snap, job: null, msgs: snap.msgs.slice(-MAX_MESSAGES) });
      data.active = snap.id;
      trimSessions();
      save();
      return true;
    },
    clearAll() {
      data = { v: 1, active: null, sessions: [] };
      memoryOnly = false;
      save();
    }
  };
}

if (typeof module !== "undefined") module.exports = { createStore };