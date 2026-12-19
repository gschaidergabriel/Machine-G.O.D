/* Machine God Desk: Verbindungslogik (rein, ohne DOM, testbar mit node --test). Nur Text/Zahlen, keine Geheimnisse. */
(function (root) {
  'use strict';

  function clean(s, n) {
    return String(s == null ? '' : s).replace(/<[^>]*>/g, ' ').replace(/[\u0000-\u001f\u007f]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, n || 160);
  }

  /* Fehlertext fuer Menschen. kind: 'net' (fetch scheiterte), 'timeout', sonst aus HTTP-Status/Text. */
  function humanError(raw, status, kind) {
    var t = clean(raw, 200), low = t.toLowerCase();
    if (kind === 'timeout') return 'Zeitüberschreitung: Machine God antwortet gerade nicht. Die Seite versucht es weiter.';
    if (kind === 'net') return 'Keine Verbindung zum Desk-Server. Er läuft nur, solange Machine God gestartet ist (Terminal: mgd open).';
    if (/bridge did not complete|initiali[sz]/.test(low)) return 'Die VM startet noch und ist nicht fertig. Die Seite verbindet sich von selbst.';
    if (status === 502 || status === 504 || /gui not reachable|not reachable/.test(low)) return 'Die VM antwortet nicht (aus oder startet noch). Terminal: mgd up.';
    if (status === 401 || status === 403) return 'Zugriff abgelehnt. Die Sitzung ist abgelaufen oder die Seite kam von einer anderen Adresse: Seite neu laden (Strg+R).';
    if (status === 404) return 'Diese Funktion gibt es in der laufenden VM noch nicht.';
    if (status === 413) return 'Die Nachricht ist zu groß.';
    if (status === 429) return 'Zu viele Anfragen in kurzer Zeit. Kurz warten und nochmal versuchen.';
    if (status >= 500) return 'Serverfehler (HTTP ' + status + ')' + (t && !/^http \d+$/i.test(t) ? ': ' + t.slice(0, 100) : '.');
    if (!t) return status ? 'Unbekannter Fehler (HTTP ' + status + ').' : 'Unbekannter Fehler.';
    return t;
  }

  /* Wartezeit bis zum naechsten Versuch: ok = normaler Takt, danach 1.5 s verdoppelt bis 15 s */
  function nextDelay(fails, okMs) {
    if (!fails || fails < 1) return okMs || 5000;
    return Math.min(15000, 1500 * Math.pow(2, Math.min(fails, 10) - 1));
  }

  /* Gesamtzustand. p = {desk: bool, gui: 'aus'|'startet'|'bereit'|null, auth: {effective, omnibrain_ok}|null} */
  var TEXTS = {
    deskaus: { level: 'bad', label: 'Desk-Server aus', hint: 'Port 8867 antwortet nicht. Im Terminal "mgd open" ausführen. Diese Seite verbindet sich danach selbst.', cmd: 'mgd open' },
    vmaus: { level: 'bad', label: 'VM aus', hint: 'Im Terminal "mgd up" ausführen (Start dauert bis zu 2 Minuten). Diese Seite verbindet sich danach selbst.', cmd: 'mgd up' },
    startet: { level: 'warn', label: 'VM startet', hint: 'Die VM fährt hoch (bis zu 2 Minuten). Nichts zu tun, die Seite verbindet sich selbst.', cmd: '' },
    omnigetrennt: { level: 'warn', label: 'Omni-Brain getrennt', hint: 'Antworten schlagen fehl, bis das Omni-Brain wieder erreichbar ist. Die VM selbst läuft.', cmd: '' },
    bereit: { level: 'ok', label: 'bereit', hint: '', cmd: '' },
    pruefe: { level: 'off', label: 'prüfe…', hint: '', cmd: '' }
  };
  function summarize(p) {
    var key;
    if (!p) key = 'pruefe';
    else if (p.desk === false) key = 'deskaus';
    else if (p.gui === 'aus') key = 'vmaus';
    else if (p.gui === 'startet') key = 'startet';
    else if (p.gui === 'bereit') {
      var a = p.auth;
      if (a && !a.error && a.effective === 'omni' && a.omnibrain_ok === false) key = 'omnigetrennt';
      else if (a && a.error && /bridge did not complete|initiali[sz]/i.test(String(a.error))) key = 'startet';
      else key = 'bereit';
    } else key = 'pruefe';
    var t = TEXTS[key];
    return { key: key, level: t.level, label: t.label, hint: t.hint, cmd: t.cmd };
  }

  /* Der Desk-Server meldet {gui: {tcp: bool, http: int}}; daraus der Zustand der VM-GUI */
  function guiState(g) {
    if (!g || g.tcp === false) return 'aus';
    if (g.http >= 200 && g.http < 300) return 'bereit';
    return 'startet';
  }

  var api = { humanError: humanError, nextDelay: nextDelay, summarize: summarize, guiState: guiState, clean: clean };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MgdConn = api;
})(typeof window !== 'undefined' ? window : globalThis);
