/* Willhaben page native in the Desk: status + safe switches for everything built around Willhaben (Wache, lists, pickup window, old-chat loader,
   combine, origin, wishlist, interests, profile feed, appointments, deactivation probe, logs). Data comes from the host bridge sync/mgd_willhaben.py (port 8880).
   Vanilla ES5, textContent only. window.MGWillhaben = { mount, parseWache, parseSwitch, lastRun, lage, timerLine, STR, ... }. */
(function (root) {
  'use strict';
  var STR = {
    de: {
      title: 'Willhaben', sub: 'Alles, was für Willhaben gebaut wurde, an einem Ort: sehen, was die Wache tut, und die wichtigsten Schalter. Nachrichten schreibt hier nichts von selbst.',
      reload: 'Aktualisieren', loading: 'lädt …', down: 'Die Willhaben-Brücke ist nicht erreichbar. Läuft sie? („mgd up“)', l_chat: 'Willhaben-Chats öffnen', l_ads: 'Meine Anzeigen öffnen',
      lage: 'Modus „{m}“ · Timer {t} · letzter Lauf {z} {r} · {n} Sendungen in 24 Stunden', tm_on: 'läuft', tm_off: 'AUS', run_ok: 'ok', run_bad: 'mit Fehler', run_unk: '(unbekannt)',
      c_wache: 'Willhaben-Wache', c_wache_d: 'Liest alle 10 Minuten deine Willhaben-Chats und beantwortet einfache Anfragen. Wichtiges (Preis, Adresse, Termin, Zusagen) meldet sie nur und antwortet nie selbst.',
      mode: 'Modus', mode_now: 'Jetzt', timer: 'Zeitschaltung', last: 'Letzter Lauf', sent24: 'Gesendet in 24 Stunden', chats: 'Bekannte Chats', running: 'Die Wache läuft gerade.',
      m_aus: 'Aus', m_nur: 'Nur melden', m_erst: 'Erstanfragen', m_voll: 'Voll',
      m_aus_d: 'Die Wache tut nichts.', m_nur_d: 'Sie liest mit und meldet, antwortet aber nie.', m_erst_d: 'Sie antwortet nur auf allererste Anfragen.', m_voll_d: 'Sie antwortet auch auf einfache Folgenachrichten und bedankt sich am Schluss.',
      sure_mode: 'Modus wirklich auf „{m}“ stellen? Das gilt sofort für den nächsten Lauf.', yes: 'Ja, ändern', no: 'Abbrechen', mode_set: 'Modus ist jetzt „{m}“.',
      dry: 'Probelauf', dry_d: 'Liest die echten Chats und zeigt, was die Wache tun würde. Sendet nie etwas.', tests: 'Testfälle', tests_d: 'Prüft die Regeln mit erfundenen Chats, ganz ohne Willhaben.',
      job_run: 'läuft …', job_done: 'fertig', job_fail: 'Fehler (Code {c})', job_none: 'Noch nicht gestartet.',
      c_lists: 'Sperrliste und „Nur melden“', c_lists_d: 'Auf diesen Listen antwortet die Wache nie selbst, sie meldet nur.',
      sperr: 'Sperrliste (Personen)', sperr_d: 'Name oder Anfang davon, zum Beispiel „Frau Alice“.', manuell: 'Nur-melden-Inserate', manuell_d: 'Ein Stück vom Titel des Inserats, zum Beispiel „Anhängerverleih“.',
      add: 'Hinzufügen', del: 'Entfernen', ph_entry: 'Eintrag (max. 80 Zeichen)', empty: 'Die Liste ist leer.', need_entry: 'Bitte einen Eintrag eingeben.', bad_entry: 'Der Eintrag darf höchstens 80 Zeichen haben, kein # und keinen Zeilenumbruch.',
      sure_add: '„{e}“ in diese Liste aufnehmen? Davor wird eine Sicherung angelegt.', sure_del: '„{e}“ aus dieser Liste entfernen? Davor wird eine Sicherung angelegt.', list_ok: 'Gespeichert (Sicherung: {b}).',
      c_fen: 'Abholfenster', c_fen_d: 'Solange ein Fenster offen ist, hängt die Wache einen festen Satz mit Ort und Zeit an ihre Antworten.', f_place: 'Ort', f_note: 'Notiz', f_active: 'Aktiv', f_inactive: 'Nicht aktiv (alle Fenster vorbei oder abgestellt)',
      f_off_flag: 'Abgestellt', f_none: 'Kein Abholfenster eingerichtet.', f_past: 'vorbei', f_h: '{a} bis {b} Uhr', f_off: 'Sofort aus', sure_fen: 'Abholfenster sofort ausschalten? Das Einschalten geht danach nur über Machine God im Chat.', fen_ok: 'Abholfenster ist aus.',
      c_alt: 'Altchat-Nachlader', c_alt_d: 'Holt ältere Chats über Wochen in winzigen Häppchen nach, damit die Kontakt-Profile vollständig werden. Nur lesen, sehr langsam.',
      sw: 'Schalter', on: 'AN', off: 'AUS', b_on: 'Einschalten', b_off: 'Ausschalten', sure_sw: '„{n}“ wirklich {a}?', a_on: 'einschalten', a_off: 'ausschalten', sw_ok: 'Schalter gesetzt.',
      c_komb: 'Willhaben + WhatsApp zusammenführen', c_komb_d: 'Erkennt, wenn dieselbe Person bei Willhaben und per WhatsApp schreibt, und führt die Kontakte zu einem zusammen. Nur bei sicheren Belegen.', komb_try: 'Vorschau (ändert nichts)',
      c_her: 'Herkunft: KI oder Andreas', c_her_d: 'Zeigt, welche Nachrichten die KI gesendet hat (und nicht du selbst). Letzte Einträge:', her_none: 'Keine Einträge.',
      c_wl: 'Wunschliste', c_wl_d: 'Sucht stündlich nach verschenkten oder extrem günstigen Artikeln deiner Wunschliste.', c_int: 'Interessen-Tracker', c_int_d: 'Liest deine Chatliste und meldet Änderungen bei Inseraten, für die du dich interessierst.',
      hits: 'Zuletzt gemeldet', of: 'von {n} insgesamt', search: 'Auf Willhaben suchen', open_ad: 'Inserat öffnen', no_hits: 'Noch keine Treffer.', you_last: 'du zuletzt', st_active: 'aktiv', st_deleted: 'gelöscht', st_sold: 'verkauft', st_passive: 'deaktiviert',
      t_last: 'zuletzt', t_busy: 'läuft gerade', t_idle: 'wartet', t_fail: 'letzter Lauf fehlgeschlagen', t_off: 'Timer ist aus',
      c_prof: 'Profil-Feed', c_prof_d: 'Was die Wache liest, geht in die Kontakt-Profile (Profil-Sammler, läuft eigenständig).', p_lines: 'Zeilen im Feed', p_changed: 'zuletzt geändert',
      c_term: 'Termine und Kontakte', c_term_d: 'Das passiert automatisch, du musst nichts tun:',
      i1: 'Abholer bekommt Kontakt und Termin im Kalender, sobald Adresse oder Telefonnummer vorliegen (sonst nur der Termin).', i2: 'Uhrzeit und Tag aus dem Chat werden als Termin eingetragen, Vorschläge mit „?“.',
      i3: 'PLZ, Ort und Fahrzeit werden im Termin nachgetragen.', i4: 'Ein Notizblock im Termin fasst den Chat zusammen.', i5: 'Am Vorabend kommt eine kurze Erinnerung an den Abholer.', i6: 'Wer nur „ok, ich melde mich“ sagt, bekommt einmal ein Dankeschön.',
      i7: 'Ist das Ding an andere vergeben, kommt ein Trotzdem-Danke, höchstens mit einer Werbung je Chat.', i8: 'Anhänger-Anfragen bekommen automatisch einen Termin.', i9: 'Nachfrage, wenn jemand zugesagt hat und lange nichts mehr kommt.',
      term_load: 'Kommende Termine laden', term_none: 'Keine Willhaben-Termine in den nächsten 7 Tagen.', term_note: 'Gelesen aus dem Kalender OFFICE (nächste 7 Tage).',
      c_deact: 'Inserat deaktivieren', c_deact_d: 'Hier kannst du nur eine Probe machen: sie zeigt, ob die Anzeige gefunden wird, und ändert nichts.', ph_id: 'Anzeigen-Nummer (nur Ziffern)', probe: 'Probe',
      deact_hint: 'Das echte Deaktivieren sagst du Machine God im Chat. Es kann Folgen für andere haben und wird deshalb nie von dieser Seite aus gemacht.', need_id: 'Bitte die Anzeigen-Nummer eingeben (6 bis 12 Ziffern).', probing: 'Probe läuft, das kann eine Minute dauern …',
      c_log: 'Protokoll', log_wache: 'Wache', log_alt: 'Altchats', log_komb: 'Zusammenführen', log_none: 'Kein Protokoll vorhanden.',
      err_generic: 'Das hat nicht geklappt.'
    },
    en: {
      title: 'Willhaben', sub: 'Everything built for Willhaben in one place: see what the watcher does and use the main switches. Nothing here sends messages by itself.',
      reload: 'Refresh', loading: 'loading …', down: 'The Willhaben bridge is not reachable. Is it running? ("mgd up")', l_chat: 'Open Willhaben chats', l_ads: 'Open my ads',
      lage: 'Mode "{m}" · timer {t} · last run {z} {r} · {n} messages sent in 24 hours', tm_on: 'running', tm_off: 'OFF', run_ok: 'ok', run_bad: 'with an error', run_unk: '(unknown)',
      c_wache: 'Willhaben watcher', c_wache_d: 'Reads your Willhaben chats every 10 minutes and answers simple requests. Anything important (price, address, date, promises) it only reports and never answers itself.',
      mode: 'Mode', mode_now: 'Now', timer: 'Schedule', last: 'Last run', sent24: 'Sent in 24 hours', chats: 'Known chats', running: 'The watcher is running right now.',
      m_aus: 'Off', m_nur: 'Report only', m_erst: 'First requests', m_voll: 'Full',
      m_aus_d: 'The watcher does nothing.', m_nur_d: 'It reads along and reports, but never answers.', m_erst_d: 'It only answers very first requests.', m_voll_d: 'It also answers simple follow-ups and says thanks at the end.',
      sure_mode: 'Really set the mode to "{m}"? It applies to the next run.', yes: 'Yes, change', no: 'Cancel', mode_set: 'Mode is now "{m}".',
      dry: 'Dry run', dry_d: 'Reads the real chats and shows what the watcher would do. Never sends anything.', tests: 'Test cases', tests_d: 'Checks the rules with made-up chats, without Willhaben.',
      job_run: 'running …', job_done: 'done', job_fail: 'error (code {c})', job_none: 'Not started yet.',
      c_lists: 'Block list and "report only"', c_lists_d: 'On these lists the watcher never answers itself, it only reports.',
      sperr: 'Block list (people)', sperr_d: 'A name or its beginning, for example "Frau Alice".', manuell: 'Report-only ads', manuell_d: 'Part of the ad title, for example "Anhängerverleih".',
      add: 'Add', del: 'Remove', ph_entry: 'Entry (max. 80 characters)', empty: 'The list is empty.', need_entry: 'Please enter an entry.', bad_entry: 'The entry may have at most 80 characters, no # and no line break.',
      sure_add: 'Add "{e}" to this list? A backup is made first.', sure_del: 'Remove "{e}" from this list? A backup is made first.', list_ok: 'Saved (backup: {b}).',
      c_fen: 'Pickup window', c_fen_d: 'While a window is open the watcher appends a fixed sentence with place and time to its answers.', f_place: 'Place', f_note: 'Note', f_active: 'Active', f_inactive: 'Not active (all windows over or switched off)',
      f_off_flag: 'Switched off', f_none: 'No pickup window set up.', f_past: 'over', f_h: '{a} to {b} h', f_off: 'Switch off now', sure_fen: 'Switch the pickup window off right now? Switching it on again only works through Machine God in the chat.', fen_ok: 'Pickup window is off.',
      c_alt: 'Old-chat loader', c_alt_d: 'Fetches older chats over weeks in tiny steps so the contact profiles become complete. Read only, very slow.',
      sw: 'Switch', on: 'ON', off: 'OFF', b_on: 'Switch on', b_off: 'Switch off', sure_sw: 'Really {a} "{n}"?', a_on: 'switch on', a_off: 'switch off', sw_ok: 'Switch set.',
      c_komb: 'Combine Willhaben + WhatsApp', c_komb_d: 'Notices when the same person writes on Willhaben and on WhatsApp and merges the contacts into one. Only with safe evidence.', komb_try: 'Preview (changes nothing)',
      c_her: 'Origin: AI or Andreas', c_her_d: 'Shows which messages the AI sent (and not you). Latest entries:', her_none: 'No entries.',
      c_wl: 'Wish list', c_wl_d: 'Hourly search for given-away or extremely cheap items on your wish list.', c_int: 'Interest tracker', c_int_d: 'Reads your chat list and reports changes on ads you are interested in.',
      hits: 'Last reported', of: 'of {n} in total', search: 'Search on Willhaben', open_ad: 'Open ad', no_hits: 'No hits yet.', you_last: 'you wrote last', st_active: 'active', st_deleted: 'deleted', st_sold: 'sold', st_passive: 'deactivated',
      t_last: 'last', t_busy: 'running now', t_idle: 'waiting', t_fail: 'last run failed', t_off: 'timer is off',
      c_prof: 'Profile feed', c_prof_d: 'What the watcher reads goes into the contact profiles (profile collector, runs on its own).', p_lines: 'lines in the feed', p_changed: 'last changed',
      c_term: 'Appointments and contacts', c_term_d: 'This happens automatically, you need to do nothing:',
      i1: 'A pickup person gets a contact and a calendar entry once an address or phone number is known (otherwise only the entry).', i2: 'Day and time from the chat become an appointment, suggestions are marked with "?".',
      i3: 'Postcode, place and travel time are added to the appointment.', i4: 'A note block in the appointment sums up the chat.', i5: 'The evening before, the pickup person gets a short reminder.', i6: 'Someone who only says "ok, I will get back to you" gets one thank-you.',
      i7: 'If the item went to someone else, a thank-you follows, with at most one advert per chat.', i8: 'Trailer requests get an appointment automatically.', i9: 'A nudge when someone agreed and then went quiet.',
      term_load: 'Load upcoming appointments', term_none: 'No Willhaben appointments in the next 7 days.', term_note: 'Read from the OFFICE calendar (next 7 days).',
      c_deact: 'Deactivate an ad', c_deact_d: 'Here you can only run a probe: it shows whether the ad is found and changes nothing.', ph_id: 'Ad number (digits only)', probe: 'Probe',
      deact_hint: 'Tell Machine God in the chat to really deactivate it. It can affect other people, so it is never done from this page.', need_id: 'Please enter the ad number (6 to 12 digits).', probing: 'Probe running, this can take a minute …',
      c_log: 'Log', log_wache: 'Watcher', log_alt: 'Old chats', log_komb: 'Combine', log_none: 'No log available.',
      err_generic: 'That did not work.'
    }
  };
  var CSS = '.wh{position:absolute;inset:0;overflow:auto;background:radial-gradient(1200px 600px at 20% -10%,#0f3a3a,#15131f 60%);color:#e9f3f1;font:17.5px/1.5 system-ui,sans-serif}' +
    '.wh-in{max-width:1000px;margin:0 auto;padding:28px 24px 60px}' +
    '.wh h2{margin:0 0 4px;font-size:28px;background:linear-gradient(120deg,#3be8b0,#14b8d4);-webkit-background-clip:text;background-clip:text;color:transparent}' +
    '.wh-sub{opacity:.78;margin:0 0 10px}.wh-lage{font-size:18.5px;font-weight:600;padding:10px 16px;border-radius:14px;border:1px solid #1f6f66;background:rgba(20,70,66,.45);margin:8px 0}' +
    '.wh-lage.bad{border-color:#b04a58;background:rgba(90,30,40,.45)}' +
    '.wh-top{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:8px 0}' +
    '.wh-card{border:1px solid #24504d;border-radius:16px;padding:16px 18px;margin:18px 0;background:rgba(14,28,30,.82);animation:wh-in .3s both}' +
    '.wh-card h3{margin:0 0 4px;font-size:21px;color:#6ff0cb}.wh-d{opacity:.75;font-size:16px;margin:0 0 10px}' +
    '.wh-kv{display:grid;grid-template-columns:max-content 1fr;gap:4px 16px;margin:8px 0;font-size:17px}.wh-kv span:nth-child(odd){opacity:.65}' +
    '.wh-big{font-size:22px;font-weight:700}.wh-ok{color:#5cf0b8}.wh-bad{color:#ff7a8a}.wh-mut{opacity:.65}' +
    '.wh-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px}' +
    '.wh button.b,.wh a.b{padding:8px 16px;border-radius:999px;border:1px solid #2b6a63;background:#12302f;color:#f1faf8;font:600 15.5px system-ui;cursor:pointer;text-decoration:none;display:inline-block}' +
    '.wh button.b:hover,.wh a.b:hover{border-color:#3be8b0}.wh button.pri{background:linear-gradient(120deg,#12a37f,#0e8fb0);border-color:transparent}.wh button.sel{outline:2px solid #3be8b0}' +
    '.wh button:disabled{opacity:.5;cursor:wait}.wh button:focus-visible,.wh input:focus-visible,.wh a:focus-visible{outline:2px solid #3be8b0;outline-offset:2px}' +
    '.wh input{padding:8px 12px;border-radius:10px;border:1px solid #2b6a63;background:#0a1516;color:#f1faf8;font:16px system-ui;min-width:260px}' +
    '.wh-modes{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin-top:10px}' +
    '.wh-mode{text-align:left;border:1px solid #2b6a63;border-radius:12px;padding:10px 12px;background:#10282a;color:#f1faf8;cursor:pointer;font:16px system-ui}.wh-mode b{display:block;font-size:18px}.wh-mode.on{border-color:#3be8b0;box-shadow:0 0 0 1px rgba(59,232,176,.4);background:#123b38}' +
    '.wh-mode small{display:block;opacity:.7;margin-top:2px;font-size:14.5px}' +
    '.wh-list{margin:6px 0;padding:0;list-style:none}.wh-list li{display:flex;gap:10px;align-items:center;padding:6px 0;border-bottom:1px solid #1d3b3a}.wh-list .n{font-weight:600}.wh-list .c{opacity:.6;font-size:14.5px;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
    '.wh-two{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:18px}.wh-two h4{margin:6px 0 2px;font-size:17.5px}' +
    '.wh pre{margin:8px 0 0;padding:10px 12px;border-radius:10px;background:#081012;border:1px solid #1d3b3a;font:13.5px/1.45 ui-monospace,monospace;white-space:pre-wrap;word-break:break-word;max-height:340px;overflow:auto}' +
    '.wh-ask{margin-top:8px;padding:8px 12px;border-radius:10px;border:1px solid #3be8b0;background:#0e2a28;display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:16px}' +
    '.wh-msg{margin-top:8px;font-size:15.5px}.wh-msg.err{color:#ff7a8a}' +
    '.wh-hit{padding:6px 0;border-bottom:1px solid #1d3b3a;font-size:16px}.wh-hit a{color:#6ff0cb}.wh-hit .m{opacity:.6;font-size:14px}' +
    '.wh ul.info{margin:6px 0 0 20px;padding:0}.wh ul.info li{margin:3px 0}' +
    '.wh-tabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:6px}' +
    '@keyframes wh-in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}@media(prefers-reduced-motion:reduce){.wh *{animation:none!important;transition:none!important}}';

  var MODES = ['aus', 'nur-melden', 'erstanfragen', 'voll'], MODE_KEY = { 'aus': 'aus', 'nur-melden': 'nur', 'erstanfragen': 'erst', 'voll': 'voll' };
  function fmt(s, o) { return String(s).replace(/\{(\w+)\}/g, function (_, k) { return o[k] == null ? '' : String(o[k]); }); }
  function splitList(v) { return String(v || '').split(',').map(function (x) { return x.trim(); }).filter(Boolean); }

  /* pure: text of the Wache status command -> structure (never throws, missing parts stay empty) */
  function parseWache(text) {
    var out = { modus: '', sperr: [], manuell: [], chats: null, sendungen24: null, log: [], timer: '' }, lines = String(text || '').split('\n'), inLog = false, m;
    lines.forEach(function (l) {
      if (inLog && /^Timer:/.test(l)) inLog = false;
      if (inLog) { if (l.trim()) out.log.push(l.trim()); return; }
      if ((m = /^Modus:\s*(.*)$/.exec(l))) out.modus = m[1].trim();
      else if ((m = /^Sperrliste:\s*(.*)$/.exec(l))) out.sperr = splitList(m[1]);
      else if ((m = /^Manuelle Inserate:\s*(.*)$/.exec(l))) out.manuell = splitList(m[1]);
      else if ((m = /^Chats im Zustand:\s*(\d+)/.exec(l))) { out.chats = +m[1]; if ((m = /Sendungen letzte 24h:\s*(\d+)/.exec(l))) out.sendungen24 = +m[1]; }
      else if (/^Letzte Logzeilen:/.test(l)) inLog = true;
      if ((m = /^Timer:\s*(.*)$/.exec(l))) out.timer = m[1].trim();
    });
    return out;
  }
  /* pure: newest "Lauf ok" vs. newest error line among the log lines -> {zeit, ok: true|false|null} */
  function lastRun(log) {
    var i, l, m;
    for (i = (log || []).length - 1; i >= 0; i--) {
      l = log[i]; m = /^(\d{4}-\d\d-\d\d) (\d\d:\d\d):\d\d (.*)$/.exec(l); if (!m) continue;
      if (/Lauf ok/.test(m[3])) return { zeit: m[2], tag: m[1], ok: true };
      if (/MELDUNG|FEHLER|fehlgeschlagen/i.test(m[3])) return { zeit: m[2], tag: m[1], ok: false };
    }
    return { zeit: '', tag: '', ok: null };
  }
  /* pure: output of wh-altchats / wh-kombinieren status -> { on, rows: [[key, value]] } ("Schalter: AN|an|AUS|aus") */
  function parseSwitch(text) {
    var rows = [], on = null;
    String(text || '').split('\n').forEach(function (l) {
      var m = /^([^:]{1,40}):\s*(.*)$/.exec(l); if (!m) return;
      if (/^Schalter$/i.test(m[1])) on = /^an$/i.test(m[2].trim()); else rows.push([m[1].trim(), m[2].trim()]);
    });
    return { on: on, rows: rows };
  }
  /* pure: a systemd timer/service summary from the bridge -> { key, busy, fail, off } */
  function timerState(t) {
    t = t || {};
    return { busy: t.s_ActiveState === 'activating' || t.s_ActiveState === 'active', fail: t.s_Result != null && t.s_Result !== '' && t.s_Result !== 'success', off: t.t_ActiveState !== 'active', last: t.t_LastTriggerUSec || '' };
  }
  function timerLine(t, S) {
    var s = timerState(t), parts = [];
    if (s.off) return S.t_off;
    parts.push(s.busy ? S.t_busy : s.fail ? S.t_fail : S.t_idle);
    if (s.last) parts.push(S.t_last + ' ' + s.last.replace(/^\w{3} /, ''));
    return parts.join(' · ');
  }
  /* pure: the one-sentence situation line for the page head */
  function lage(st, S) {
    var w = parseWache(st && st.wache && st.wache.text), r = lastRun(w.log), on = w.timer === 'active';
    return fmt(S.lage, { m: w.modus || '?', t: on ? S.tm_on : S.tm_off, z: r.zeit || '–', r: r.ok === true ? S.run_ok : r.ok === false ? S.run_bad : S.run_unk, n: w.sendungen24 == null ? '?' : w.sendungen24 });
  }
  function modeLabel(m, S) { return S['m_' + (MODE_KEY[m] || 'aus')] || m; }
  function validId(s) { return /^\d{6,12}$/.test(String(s || '').trim()); }
  function validEntry(s) { s = String(s || '').trim(); return s.length >= 1 && s.length <= 80 && !/[\u0000-\u001f\u007f#]/.test(s); }
  function searchUrl(title) { return 'https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword=' + encodeURIComponent(String(title || '').slice(0, 100)); }
  function fmtTime(sec) { if (!sec) return ''; var d = new Date(sec * 1000), p = function (n) { return (n < 10 ? '0' : '') + n; }; return p(d.getDate()) + '.' + p(d.getMonth() + 1) + '. ' + p(d.getHours()) + ':' + p(d.getMinutes()); }

  function mount(node, o) {
    o = o || {}; var S = STR[o.lang === 'en' ? 'en' : 'de'], doc = node.ownerDocument || root.document, base = o.api !== undefined ? o.api : (root.location ? root.location.protocol + '//' + root.location.hostname + ':8880' : '');
    css(doc);
    function E(tag, cls, txt) { var e = doc.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
    function api(path, body) {
      var init = body ? { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
      return root.fetch(base + '/willhaben/' + path, init).then(function (r) { return r.json(); });
    }
    function btn(label, cls, fn) { var b = E('button', 'b' + (cls ? ' ' + cls : ''), label); b.type = 'button'; if (fn) b.onclick = fn; return b; }
    function ask(host, text, yesLabel, fn) {   /* inline confirmation (one at a time per host) */
      var old = host.querySelector('.wh-ask'); if (old) old.remove();
      var a = E('div', 'wh-ask'); a.appendChild(E('span', null, text));
      var y = btn(yesLabel || S.yes, 'pri', function () { a.remove(); fn(); }), n = btn(S.no, '', function () { a.remove(); });
      a.appendChild(y); a.appendChild(n); host.appendChild(a); try { y.focus(); } catch (e) { /* ignore */ }
    }
    function card(title, desc) { var c = E('div', 'wh-card'); c.appendChild(E('h3', null, title)); if (desc) c.appendChild(E('p', 'wh-d', desc)); return c; }
    function kv(c, rows) { var g = E('div', 'wh-kv'); rows.forEach(function (r) { g.appendChild(E('span', null, r[0])); var v = E('span', r[2] || '', r[1]); g.appendChild(v); }); c.appendChild(g); return g; }
    function msgBox(c) { var m = E('div', 'wh-msg'); c.appendChild(m); return function (t, err) { m.textContent = t || ''; m.className = 'wh-msg' + (err ? ' err' : ''); }; }
    function ex(s) { return s.error || S.err_generic; }

    node.textContent = '';
    var wrap = E('div', 'wh'), inn = E('div', 'wh-in'); wrap.appendChild(inn); node.appendChild(wrap);
    inn.appendChild(E('h2', null, S.title)); inn.appendChild(E('p', 'wh-sub', S.sub));
    var lageEl = E('div', 'wh-lage', S.loading), top = E('div', 'wh-top'), body = E('div');
    var rb = btn(S.reload, 'pri', function () { load(); });
    top.appendChild(rb);
    [['l_chat', 'https://www.willhaben.at/iad/myprofile/chat'], ['l_ads', 'https://www.willhaben.at/iad/myprofile/myadverts']].forEach(function (l) {
      var a = E('a', 'b', S[l[0]]); a.href = l[1]; a.target = '_blank'; a.rel = 'noopener noreferrer'; top.appendChild(a);
    });
    inn.appendChild(lageEl); inn.appendChild(top); inn.appendChild(body);
    var st = null, logName = 'wache', jobTimer = null;

    function render(d) {
      body.textContent = '';
      if (!d || d.error) { lageEl.textContent = S.down; lageEl.className = 'wh-lage bad'; return; }
      st = d; lageEl.textContent = lage(d, S); lageEl.className = 'wh-lage';
      var w = parseWache(d.wache.text), r = lastRun(w.log);
      if (r.ok === false || w.timer !== 'active') lageEl.className = 'wh-lage bad';
      body.appendChild(cardWache(d, w, r)); body.appendChild(cardLists(d)); body.appendChild(cardFenster(d.abholfenster));
      body.appendChild(cardSwitch('c_alt', 'c_alt_d', 'altchats', d.altchats)); body.appendChild(cardKomb(d.kombinieren)); body.appendChild(cardHerkunft(d.herkunft));
      body.appendChild(cardHits(d, 'wunschliste')); body.appendChild(cardHits(d, 'interessen')); body.appendChild(cardProfil(d));
      body.appendChild(cardTermine()); body.appendChild(cardDeact()); body.appendChild(cardLog());
    }

    function cardWache(d, w, r) {
      var c = card(S.c_wache, S.c_wache_d), say;
      kv(c, [[S.mode_now, modeLabel(w.modus, S), 'wh-big'], [S.timer, w.timer === 'active' ? S.tm_on : S.tm_off, w.timer === 'active' ? 'wh-ok' : 'wh-bad'],
        [S.last, r.ok === null ? '–' : (r.tag ? r.tag + ' ' : '') + r.zeit + ' ' + (r.ok ? S.run_ok : S.run_bad), r.ok === false ? 'wh-bad' : ''], [S.sent24, w.sendungen24 == null ? '?' : String(w.sendungen24)], [S.chats, w.chats == null ? '?' : String(w.chats)]]);
      if (d.lauf_laeuft) c.appendChild(E('div', 'wh-msg', S.running));
      var modes = E('div', 'wh-modes');
      MODES.forEach(function (m) {
        var b = E('button', 'wh-mode' + (w.modus === m ? ' on' : '')); b.type = 'button'; b.appendChild(E('b', null, modeLabel(m, S))); b.appendChild(E('small', null, S['m_' + MODE_KEY[m] + '_d']));
        b.onclick = function () {
          if (w.modus === m) return;
          ask(c, fmt(S.sure_mode, { m: modeLabel(m, S) }), S.yes, function () { api('modus', { modus: m }).then(function (x) { if (x.ok) { say(fmt(S.mode_set, { m: modeLabel(m, S) })); load(); } else say(ex(x), true); }, function () { say(S.down, true); }); });
        };
        modes.appendChild(b);
      });
      c.appendChild(modes); say = msgBox(c);
      c.appendChild(jobRow('trockenlauf', S.dry, S.dry_d)); c.appendChild(jobRow('testfaelle', S.tests, S.tests_d));
      return c;
    }
    function jobRow(name, label, desc) {
      var box = E('div'), row = E('div', 'wh-row'), out = E('pre'), info = E('span', 'wh-mut');
      var b = btn(label, '', function () {
        b.disabled = true;
        api('job', { name: name }).then(function (x) { if (x.error && !x.laeuft) { info.textContent = x.error; b.disabled = false; return; } poll(); }, function () { info.textContent = S.down; b.disabled = false; });
      });
      row.appendChild(b); row.appendChild(E('span', 'wh-mut', desc)); row.appendChild(info); box.appendChild(row); box.appendChild(out); out.style.display = 'none';
      function show(s) {
        var running = s && s.laeuft; b.disabled = !!running;
        info.textContent = !s || !s.start ? '' : running ? S.job_run : s.rc === 0 ? S.job_done : fmt(S.job_fail, { c: s.rc });
        if (s && s.ausgabe) { out.style.display = ''; out.textContent = s.ausgabe; } return running;
      }
      function poll() { api('job?name=' + name).then(function (s) { if (show(s)) root.setTimeout(poll, 2000); }, function () { /* bridge gone */ }); }
      if (st && st.jobs && st.jobs[name] && show(st.jobs[name])) root.setTimeout(poll, 2000);
      return box;
    }

    function cardLists(d) {
      var c = card(S.c_lists, S.c_lists_d), two = E('div', 'wh-two'), say;
      [['sperr', 'sperr', 'sperr_d'], ['manuell', 'manuell', 'manuell_d']].forEach(function (cfg) {
        var col = E('div'), items = (d.listen && d.listen[cfg[0]]) || [], ul = E('ul', 'wh-list'), inp = E('input');
        col.appendChild(E('h4', null, S[cfg[1]])); col.appendChild(E('div', 'wh-d', S[cfg[2]]));
        if (!items.length) ul.appendChild(E('li', 'wh-mut', S.empty));
        items.forEach(function (it) {
          var li = E('li'); li.appendChild(E('span', 'n', it.eintrag)); li.appendChild(E('span', 'c', it.kommentar || ''));
          li.appendChild(btn(S.del, '', function () { ask(col, fmt(S.sure_del, { e: it.eintrag }), S.yes, function () { change(cfg[0], 'del', it.eintrag); }); })); ul.appendChild(li);
        });
        col.appendChild(ul);
        var row = E('div', 'wh-row'); inp.placeholder = S.ph_entry; inp.maxLength = 80; inp.setAttribute('aria-label', S[cfg[1]]);
        var go = btn(S.add, 'pri', function () {
          var v = inp.value.trim(); if (!v) return say(S.need_entry, true); if (!validEntry(v)) return say(S.bad_entry, true);
          ask(col, fmt(S.sure_add, { e: v }), S.yes, function () { change(cfg[0], 'add', v); });
        });
        inp.onkeydown = function (e) { if (e.key === 'Enter') go.onclick(); };
        row.appendChild(inp); row.appendChild(go); col.appendChild(row); two.appendChild(col);
      });
      function change(which, aktion, eintrag) {
        api('liste', { liste: which, aktion: aktion, eintrag: eintrag }).then(function (x) { if (x.ok) { say(fmt(S.list_ok, { b: x.backup || '–' })); load(); } else say(ex(x), true); }, function () { say(S.down, true); });
      }
      c.appendChild(two); say = msgBox(c);
      return c;
    }

    function cardFenster(f) {
      var c = card(S.c_fen, S.c_fen_d), say;
      if (!f || !f.vorhanden) { c.appendChild(E('div', 'wh-mut', S.f_none)); return c; }
      var g = kv(c, [[S.f_active, f.aktiv ? S.on : (f.aus ? S.f_off_flag : S.f_inactive), f.aktiv ? 'wh-ok' : 'wh-mut'], [S.f_place, f.ort || '–'], [S.f_note, f.notiz || '–']]);
      var ul = E('ul', 'wh-list');
      (f.fenster || []).forEach(function (x) { var li = E('li', x.vorbei ? 'wh-mut' : ''); li.appendChild(E('span', 'n', x.tag)); li.appendChild(E('span', 'c', fmt(S.f_h, { a: x.von, b: x.bis }) + (x.vorbei ? ' · ' + S.f_past : ''))); ul.appendChild(li); });
      c.appendChild(ul);
      if (f.aktiv) {
        var row = E('div', 'wh-row'); row.appendChild(btn(S.f_off, '', function () {
          ask(c, S.sure_fen, S.yes, function () { api('abholfenster/aus', {}).then(function (x) { if (x.ok) { say(S.fen_ok); load(); } else say(ex(x), true); }, function () { say(S.down, true); }); });
        })); c.appendChild(row);
      }
      say = msgBox(c);
      return c;
    }

    function cardSwitch(tk, dk, which, res) {
      var c = card(S[tk], S[dk]), say, p = parseSwitch(res && res.text), rows = p.rows;
      kv(c, [[S.sw, p.on === null ? '?' : p.on ? S.on : S.off, p.on ? 'wh-ok wh-big' : 'wh-mut wh-big']].concat(rows));
      var row = E('div', 'wh-row'), name = S[tk];
      function setTo(on) { ask(c, fmt(S.sure_sw, { n: name, a: on ? S.a_on : S.a_off }), S.yes, function () { api('schalter', { was: which, an: on }).then(function (x) { if (x.ok) { say(S.sw_ok); load(); } else say(ex(x), true); }, function () { say(S.down, true); }); }); }
      if (p.on !== true) row.appendChild(btn(S.b_on, 'pri', function () { setTo(true); }));
      if (p.on !== false) row.appendChild(btn(S.b_off, '', function () { setTo(false); }));
      c.appendChild(row); say = msgBox(c);
      return c;
    }
    function cardKomb(res) {
      var c = cardSwitch('c_komb', 'c_komb_d', 'kombinieren', res);
      c.appendChild(jobRow('kombtrocken', S.komb_try, ''));
      return c;
    }
    function cardHerkunft(h) {
      var c = card(S.c_her, S.c_her_d), pre = E('pre'); pre.textContent = (h && h.zeilen && h.zeilen.length) ? h.zeilen.join('\n') : S.her_none; c.appendChild(pre); return c;
    }
    function statusDe(s) { return S['st_' + s] || s || ''; }
    function cardHits(d, which) {
      var wl = which === 'wunschliste', c = card(wl ? S.c_wl : S.c_int, wl ? S.c_wl_d : S.c_int_d), rows = (d.treffer && d.treffer[which]) || [], tot = d.treffer && d.treffer[which + '_gesamt'];
      kv(c, [[S.timer, timerLine(d.timer && d.timer[wl ? 'wunschliste' : 'interessen'], S), timerState(d.timer && d.timer[wl ? 'wunschliste' : 'interessen']).off ? 'wh-bad' : '']]);
      c.appendChild(E('div', 'wh-d', S.hits + (tot ? ' (' + fmt(S.of, { n: tot }) + ')' : '')));
      if (!rows.length) c.appendChild(E('div', 'wh-mut', S.no_hits));
      rows.forEach(function (x) {
        var h = E('div', 'wh-hit'), line = E('div'); line.appendChild(E('b', null, x.titel || '–')); h.appendChild(line);
        var meta = wl ? [x.preis != null ? (x.preis === 0 ? '0 €' : x.preis + ' €') : '', x.ort, fmtTime(x.t)] : [x.preis, statusDe(x.status), x.letzte_ich ? S.you_last : '', (x.chat_zeit || '').replace('T', ' ')];
        h.appendChild(E('div', 'm', meta.filter(Boolean).join(' · ')));
        var url = wl ? searchUrl(x.titel) : x.link;
        if (url) { var a = E('a', null, wl ? S.search : S.open_ad); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; h.appendChild(a); }
        c.appendChild(h);
      });
      return c;
    }
    function cardProfil(d) {
      var c = card(S.c_prof, S.c_prof_d), p = d.profilfeed || {};
      kv(c, [[S.timer, timerLine(d.timer && d.timer.profil, S), timerState(d.timer && d.timer.profil).off ? 'wh-bad' : ''], [S.p_lines, String(p.zeilen || 0)], [S.p_changed, fmtTime(p.geaendert) || '–']]);
      return c;
    }
    function cardTermine() {
      var c = card(S.c_term, S.c_term_d), ul = E('ul', 'info'), out = E('div'), say;
      for (var i = 1; i <= 9; i++) ul.appendChild(E('li', null, S['i' + i]));
      c.appendChild(ul);
      var row = E('div', 'wh-row'), b = btn(S.term_load, '', function () {
        b.disabled = true; say(S.loading); out.textContent = '';
        api('termine').then(function (x) {
          b.disabled = false; say(x.fehler || '', !!x.fehler);
          if (!x.termine || !x.termine.length) { out.appendChild(E('div', 'wh-mut', S.term_none)); return; }
          x.termine.forEach(function (t) { var h = E('div', 'wh-hit'); h.appendChild(E('b', null, t.titel)); h.appendChild(E('div', 'm', t.datum + ' ' + (t.zeit || ''))); out.appendChild(h); });
          out.appendChild(E('div', 'wh-mut', S.term_note));
        }, function () { b.disabled = false; say(S.down, true); });
      });
      row.appendChild(b); c.appendChild(row); say = msgBox(c); c.appendChild(out);
      return c;
    }
    function cardDeact() {
      var c = card(S.c_deact, S.c_deact_d), row = E('div', 'wh-row'), inp = E('input'), pre = E('pre'), say;
      inp.placeholder = S.ph_id; inp.maxLength = 12; inp.setAttribute('inputmode', 'numeric'); inp.setAttribute('aria-label', S.ph_id); pre.style.display = 'none';
      var go = btn(S.probe, 'pri', function () {
        var v = inp.value.trim(); if (!validId(v)) return say(S.need_id, true);
        go.disabled = true; say(S.probing); pre.style.display = 'none';
        api('deaktivieren-probe', { id: v }).then(function (x) { go.disabled = false; say(x.error || '', !!x.error); if (x.ausgabe) { pre.style.display = ''; pre.textContent = x.ausgabe; } }, function () { go.disabled = false; say(S.down, true); });
      });
      inp.onkeydown = function (e) { if (e.key === 'Enter') go.onclick(); };
      row.appendChild(inp); row.appendChild(go); c.appendChild(row); say = msgBox(c); c.appendChild(pre); c.appendChild(E('p', 'wh-d', S.deact_hint));
      return c;
    }
    function cardLog() {
      var c = card(S.c_log), tabs = E('div', 'wh-tabs'), pre = E('pre');
      [['wache', 'log_wache'], ['altchats', 'log_alt'], ['kombinieren', 'log_komb']].forEach(function (t) {
        var b = btn(S[t[1]], logName === t[0] ? 'sel' : '', function () { logName = t[0]; Array.prototype.forEach.call(tabs.children, function (x) { x.classList.remove('sel'); }); b.classList.add('sel'); fill(); }); tabs.appendChild(b);
      });
      c.appendChild(tabs); c.appendChild(pre);
      function fill() { api('log?name=' + logName).then(function (x) { pre.textContent = x.zeilen && x.zeilen.length ? x.zeilen.join('\n') : S.log_none; pre.scrollTop = pre.scrollHeight; }, function () { pre.textContent = S.down; }); }
      fill(); return c;
    }

    function load() { if (!body.childElementCount) lageEl.textContent = S.loading; return api('status').then(render, function () { render(null); }); }
    load();
    var iv = root.setInterval ? root.setInterval(function () { if (wrap.offsetParent !== null && !body.querySelector('.wh-ask') && !!(root.document.activeElement && root.document.activeElement.matches && root.document.activeElement.matches('.wh input'))) load(); }, 60000) : null;
    return { reload: load, stop: function () { if (iv) root.clearInterval(iv); } };
  }

  function css(doc) { if (!doc.getElementById('wh-css')) { var sty = doc.createElement('style'); sty.id = 'wh-css'; sty.textContent = CSS; doc.head.appendChild(sty); } }
  root.MGWillhaben = { mount: mount, css: css, parseWache: parseWache, parseSwitch: parseSwitch, lastRun: lastRun, lage: lage, timerLine: timerLine, timerState: timerState,
    modeLabel: modeLabel, validId: validId, validEntry: validEntry, searchUrl: searchUrl, fmt: fmt, STR: STR };
  if (typeof module !== 'undefined') module.exports = root.MGWillhaben;
})(typeof window !== 'undefined' ? window : globalThis);
