/* Machine God Desk: front end logic. Needs mdRender (md.js), createStore (store.js) and MGPalette (palette.js) loaded before.
   No network except same-origin /api/* and /ui-assets/*. ES2019. */
(function () {
  'use strict';
  var $ = function (s) { return document.querySelector(s); };
  var el = function (tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
  var P = window.MGPalette;
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } }

  /* ---------- i18n: German default, English table, t(key) ---------- */
  var I18N = {
    de: {
      tagline: 'Deine KI-Werkbank auf diesem Rechner', t_banner: 'Banner ein-/ausklappen', t_palette: 'Suchen und Befehle (Strg+K)', t_voice: 'Live-Sprachmodus', tab_voice: 'Stimme', v_ph: 'Tippen statt sprechen …', v_you: 'Du', v_mic_on: 'Mikrofon an', v_mic_off: 'Mikrofon aus', v_lang: 'Sprache', v_run: 'Ausführen', v_cancel: 'Abbrechen', v_down: 'Live-Stimme nicht erreichbar (Dienst mgd-live-voice).', v_s_off: 'Offline', v_s_idle: 'Bereit', v_s_listening: 'Ich höre zu …', v_s_thinking: 'Denkt nach …', v_s_speaking: 'Spricht …', t_theme: 'Design wechseln (Dunkel/Dämmerung)', t_drawer: 'Seitenfenster (Strg+J)', nav_menu: 'Menü', nav_label: 'Navigation',
      sessions: 'Sitzungen', new_sess: 'Neue Sitzung', search_ph: 'Sitzungen durchsuchen', pin: 'Leiste fixieren', t_pin: 'Leiste fixieren (Strg+B)', t_rename: 'Zum Umbenennen klicken', chat_log: 'Chatverlauf',
      jump: 'Zum Neuesten ↓', drawer_label: 'Seitenfenster', t_resize: 'Breite ändern', close: 'Schließen', classic_new: 'In neuem Tab öffnen', comp_ph: 'Frag Machine God, etwas zu tun …', comp_label: 'Nachricht',
      attach_soon: 'Datei anhängen (oder Strg+V / hineinziehen)', t_model: 'Modell', t_mode: 'Rechte der automatischen Läufe', mode: 'Änderungen automatisch erlaubt', t_send: 'Senden (Enter)', t_stop: 'Stopp (Esc)', cmp_hint: 'Enter senden · Shift+Enter neue Zeile · / hierher springen · ? Tastenkürzel', sheet_title: 'Tastenkürzel',
      st_conn: 'Verbinde …', st_online: 'Online', st_think: 'Denkt nach …', st_off: 'Offline', st_off_omni: 'Offline (Omni Brain ist aus)',
      nav_chat: 'Chat', nav_files: 'Dateien', nav_img: 'Bildstudio', nav_search: 'Omnisearchy', nav_tube: 'EntityTube', nav_chrome: 'Browser', chrome_opened: 'Machine Gods Chrome geöffnet (eigenes Fenster)', chrome_fail: 'Chrome-Start fehlgeschlagen (Setup-Brücke 8879 aus?)', nav_tg: 'Telegram', nav_wa: 'WhatsApp', nav_chromeset: 'Browser einrichten', set_browser: 'Browser & Cookies', nav_android: 'Android-Werkbank', nav_pool: 'Pool-Gehirn', nav_dev: 'Geräte', nav_wartung: 'Wartung', nav_brain: 'Gehirn', nav_loop: 'Loop', nav_term: 'Terminal', nav_set: 'Einstellungen',
      none: 'Keine Sitzung gefunden.', no_sess: 'Noch keine Sitzungen.', rename: 'Umbenennen', rename_prompt: 'Sitzung umbenennen', del: 'Löschen', now: 'jetzt',
      hero_h: 'Woran soll Machine God arbeiten?', hero_p: 'Schreib unten los, oder starte mit einer Idee:',
      s1: 'Erkläre, was dieser Rechner gerade tut', s2: 'Finde die größten Dateien in meinem Home-Ordner', s3: 'Fasse das Projekt im aktuellen Ordner zusammen',
      working: 'Arbeitet …', retry: 'Nochmal', idle: 'bereit', work: 'arbeitet', queued: 'wartet', send: 'Senden', stop: 'Stopp',
      loop_dreams: 'Träume', dr_all: 'Alle', dr_day: 'Tagträume', dr_night: 'Nachtträume', dr_day1: 'Tagtraum', dr_night1: 'Nachttraum', dr_refl1: 'Reflexion',
      dr_none: 'Noch keine Träume. Tagträume kommen etwa alle 25 Minuten, Nachtträume im Schlaf.', dr_asleep: 'Schläft, wacht um {0}', dr_awake: 'Wach, schläft um {0}', dr_sleepoff: 'Schlaf ist aus',
      dr_now: 'Tagtraum jetzt', dr_cycle: 'Zyklus {0}', dr_respond: 'Eingehen', dr_open: 'Als Sitzung öffnen', dr_ph: 'Deine Antwort …', dr_unavail: 'Träume nicht erreichbar: ', dr_not_installed: 'Träume sind in dieser VM-Version noch nicht installiert.',
      dr_lead: 'Ich gehe auf diesen Gedanken von dir ein:', dr_counts: '{0} Tag · ', set_sleep: 'Schlaf', set_bed: 'Schläft um', set_wake: 'Wacht um', set_dd: 'Tagträume', on: 'An', off: 'Aus', saved: 'Gespeichert',
      sl_title: 'Wann gehst du schlafen?', sl_body: 'Wenn du schläfst, schläft Machine God auch und träumt: lange Nachtträume im Schlaf, kurze Tagträume tagsüber. Jederzeit änderbar unter Einstellungen.', sl_save: 'Speichern', sl_later: 'Später',
      tab_act: 'Aktivität', tab_org: 'Gehirn', tab_loop: 'Loop', loop_refl: 'Reflexionen', loop_log: 'Protokoll', loop_none: 'Noch keine Reflexionen: der Daemon reflektiert alle drei Minuten einmal.', loop_unavail: 'Loop nicht erreichbar: ', loop_copy: 'Kopieren', loop_copied: 'Kopiert', loop_more: 'Mehr', loop_less: 'Weniger', loop_beat: 'Takt', tab_con: 'Konsole', tab_set: 'Einstellungen', no_tools: 'In dieser Sitzung gab es noch keine Werkzeug-Aufrufe.', org_unavail: 'Gehirn-Status nicht verfügbar: ', no_console: 'Die klassische Ansicht ist hier nicht verfügbar.', classic_view: 'Klassische Ansicht: {0}',
      deleted: 'Sitzung gelöscht', undo: 'Rückgängig', restored: 'Sitzung wiederhergestellt', copy: 'Kopieren', copied: 'Kopiert', copy_fail: 'Kopieren fehlgeschlagen', model_set: 'Modell: {0}', model_na: 'Modell nicht verfügbar', omni_down: 'Omni Brain ist aus: Antworten schlagen fehl',
      busy_stop: 'In dieser Sitzung läuft schon etwas. Erst stoppen.', lost: 'Lauf verloren: ', run_failed: 'Der Lauf ist fehlgeschlagen', run_timeout: 'Der Lauf hat das Zeitlimit erreicht (15 Min.).', run_stopped: 'Lauf gestoppt.', no_job: 'Der Server hat keine Job-Nummer geliefert.', net_error: 'Machine God ist nicht erreichbar (Netzwerk). Läuft die VM?', filebridge_missing: 'Dateibrücke in der VM nicht verfügbar (Endpunkt fehlt). Bitte Machine God aktualisieren.', filebridge_down: 'Dateibrücke läuft nicht (Port 8868).',
      del_all_confirm: 'Alle in diesem Browser gespeicherten Sitzungen löschen? (Machine God behält sein eigenes Gedächtnis.)', all_deleted: 'Alle lokalen Sitzungen gelöscht',
      set_theme: 'Design', dusk: 'Dämmerung', dark: 'Dunkel', set_lang: 'Sprache', set_banner: 'Banner', banner_show: 'Anzeigen', set_classic: 'Klassische Konsole', open: 'Öffnen', set_clear: 'Lokale Sitzungen', clear: 'Alle löschen',
      pal_title: 'Befehlspalette', pal_ph: 'Suchen oder Befehl eingeben …', pal_empty: 'Nichts gefunden', pal_recent: 'Zuletzt', pal_foot: '↑↓ wählen · Enter ausführen · Esc schließen', g_sess: 'Sitzung', g_view: 'Ansicht', g_act: 'Aktion',
      a_new: 'Neuer Chat', a_theme: 'Design wechseln (Dunkel/Dämmerung)', a_drawer: 'Seitenfenster ein/aus', a_stop: 'Lauf stoppen', a_export: 'Sitzung exportieren (Markdown)', a_keys: 'Tastenkürzel anzeigen', a_lang: 'Sprache wechseln (Deutsch/English)', a_banner: 'Banner ein/aus', a_pin: 'Seitenleiste fixieren', a_delete: 'Aktuelle Sitzung löschen', a_focus: 'Zum Eingabefeld springen',
      exported: 'Exportiert', k_palette: 'Befehlspalette', k_focus: 'Eingabefeld fokussieren', k_send: 'Senden', k_nl: 'Neue Zeile', k_new: 'Neue Sitzung', k_rail: 'Ansicht 1 bis 7 (Chat, Dateien, Bildstudio, Omnisearchy, EntityTube, Browser, Telegram)', k_pin: 'Seitenleiste fixieren', k_drawer: 'Seitenfenster ein/aus', k_stop: 'Schließen / Lauf stoppen', k_keys: 'Diese Übersicht',
      nm_title: 'Name und Identität', nm_origin: 'Herkunft', nm_meaning: 'Bedeutung', nm_self: 'So sieht er sich selbst', nm_id: 'Entitäts-ID', nm_copy_id: 'ID kopieren', nm_alias: 'Hört auf', nm_since: 'Gewählt seit', nm_badge: 'Name von Machine God', nm_lang: 'Sprache der Bedeutung',
      tab_enc: 'Begegnungen', enc_last: 'zuletzt gesehen', enc_msgs: 'Nachrichten', enc_back: 'Zurück', enc_events: 'Verlauf', enc_first: 'erstmals', enc_err: 'Profil nicht verfügbar: ', a_name: 'Name anzeigen', a_enc: 'Begegnungen'
    },
    en: {
      tagline: 'Your AI workbench on this machine', t_banner: 'Expand/collapse banner', t_palette: 'Search and commands (Ctrl+K)', t_voice: 'Live speech mode', tab_voice: 'Voice', v_ph: 'Type instead of speaking …', v_you: 'You', v_mic_on: 'Mic on', v_mic_off: 'Mic off', v_lang: 'Language', v_run: 'Run', v_cancel: 'Cancel', v_down: 'Live voice not reachable (service mgd-live-voice).', v_s_off: 'Offline', v_s_idle: 'Ready', v_s_listening: 'Listening …', v_s_thinking: 'Thinking …', v_s_speaking: 'Speaking …', t_theme: 'Switch theme (dark/dusk)', t_drawer: 'Side panel (Ctrl+J)', nav_menu: 'Menu', nav_label: 'Navigation',
      sessions: 'Sessions', new_sess: 'New session', search_ph: 'Search sessions', pin: 'Pin sidebar', t_pin: 'Pin sidebar (Ctrl+B)', t_rename: 'Click to rename', chat_log: 'Conversation',
      jump: 'Jump to latest ↓', drawer_label: 'Side panel', t_resize: 'Resize panel', close: 'Close', classic_new: 'Open in new tab', comp_ph: 'Ask Machine God to do something …', comp_label: 'Message',
      attach_soon: 'Attach file (or Ctrl+V / drag in)', t_model: 'Model', t_mode: 'Permission mode of headless runs', mode: 'edits auto-approved', t_send: 'Send (Enter)', t_stop: 'Stop (Esc)', cmp_hint: 'Enter to send · Shift+Enter new line · / jump here · ? shortcuts', sheet_title: 'Keyboard shortcuts',
      st_conn: 'Connecting …', st_online: 'Online', st_think: 'Thinking …', st_off: 'Offline', st_off_omni: 'Offline (Omni Brain is down)',
      nav_chat: 'Chat', nav_files: 'Files', nav_img: 'Image Studio', nav_search: 'Omnisearchy', nav_tube: 'EntityTube', nav_chrome: 'Browser', chrome_opened: "Machine God's Chrome opened (own window)", chrome_fail: 'Could not start Chrome (setup bridge 8879 down?)', nav_tg: 'Telegram', nav_wa: 'WhatsApp', nav_chromeset: 'Set up the browser', set_browser: 'Browser & cookies', nav_android: 'Android Workbench', nav_pool: 'Pool Brain', nav_dev: 'Devices', nav_wartung: 'Maintenance', nav_brain: 'Brain', nav_loop: 'Loop', nav_term: 'Terminal', nav_set: 'Settings',
      none: 'No session matches.', no_sess: 'No sessions yet.', rename: 'Rename', rename_prompt: 'Rename session', del: 'Delete', now: 'now',
      hero_h: 'What should Machine God work on?', hero_p: 'Start typing below, or begin with an idea:',
      s1: 'Explain what this machine is doing right now', s2: 'Find large files in my home folder', s3: 'Summarize the project in the current folder',
      working: 'Working …', retry: 'Retry', idle: 'idle', work: 'working', queued: 'queued', send: 'Send', stop: 'Stop',
      loop_dreams: 'Dreams', dr_all: 'All', dr_day: 'Day-dreams', dr_night: 'Night-dreams', dr_day1: 'Day-dream', dr_night1: 'Night-dream', dr_refl1: 'Reflection',
      dr_none: 'No dreams yet. Day-dreams come about every 25 minutes, night-dreams during sleep.', dr_asleep: 'Asleep, wakes at {0}', dr_awake: 'Awake, sleeps at {0}', dr_sleepoff: 'Sleep is off',
      dr_now: 'Day-dream now', dr_cycle: 'Cycle {0}', dr_respond: 'Respond', dr_open: 'Open as session', dr_ph: 'Your answer …', dr_unavail: 'Dreams unavailable: ', dr_not_installed: 'Dreams are not installed in this VM version yet.',
      dr_lead: 'I am responding to this thought of yours:', dr_counts: '{0} day · ', set_sleep: 'Sleep', set_bed: 'Sleeps at', set_wake: 'Wakes at', set_dd: 'Day-dreams', on: 'On', off: 'Off', saved: 'Saved',
      sl_title: 'When do you go to sleep?', sl_body: 'When you sleep, Machine God sleeps too and dreams: long night-dreams while asleep, short day-dreams during the day. Changeable any time in Settings.', sl_save: 'Save', sl_later: 'Later',
      tab_act: 'Activity', tab_org: 'Brain', tab_loop: 'Loop', loop_refl: 'Reflections', loop_log: 'Log', loop_none: 'No reflections yet: the daemon reflects once every three minutes.', loop_unavail: 'Loop unavailable: ', loop_copy: 'Copy', loop_copied: 'Copied', loop_more: 'More', loop_less: 'Less', loop_beat: 'Beat', tab_con: 'Console', tab_set: 'Settings', no_tools: 'No tool calls in this session yet.', org_unavail: 'Brain status unavailable: ', no_console: 'The classic view is not available here.', classic_view: 'Classic view: {0}',
      deleted: 'Session deleted', undo: 'Undo', restored: 'Session restored', copy: 'Copy', copied: 'Copied', copy_fail: 'Copy failed', model_set: 'Model: {0}', model_na: 'model unavailable', omni_down: 'Omni Brain is down: answers will fail',
      busy_stop: 'A run is active in this session. Stop it first.', lost: 'Lost the run: ', run_failed: 'The run failed', run_timeout: 'The run hit the time limit (15 min).', run_stopped: 'Run stopped.', no_job: 'The server did not return a job id.', net_error: 'Machine God is not reachable (network). Is the VM running?', filebridge_missing: 'File bridge in VM not available (endpoint missing). Please update Machine God.', filebridge_down: 'File bridge is not running (port 8868).',
      del_all_confirm: 'Delete all sessions stored in this browser? (Machine God keeps its own memory.)', all_deleted: 'All local sessions deleted',
      set_theme: 'Theme', dusk: 'Dusk', dark: 'Dark', set_lang: 'Language', set_banner: 'Banner', banner_show: 'Show', set_classic: 'Classic console', open: 'Open', set_clear: 'Local sessions', clear: 'Delete all',
      pal_title: 'Command palette', pal_ph: 'Search or type a command …', pal_empty: 'Nothing found', pal_recent: 'Recent', pal_foot: '↑↓ select · Enter run · Esc close', g_sess: 'Session', g_view: 'View', g_act: 'Action',
      a_new: 'New chat', a_theme: 'Toggle theme (dark/dusk)', a_drawer: 'Toggle side panel', a_stop: 'Stop run', a_export: 'Export session (Markdown)', a_keys: 'Show keyboard shortcuts', a_lang: 'Switch language (Deutsch/English)', a_banner: 'Toggle banner', a_pin: 'Pin sidebar', a_delete: 'Delete current session', a_focus: 'Focus the composer',
      exported: 'Exported', k_palette: 'Command palette', k_focus: 'Focus the composer', k_send: 'Send', k_nl: 'New line', k_new: 'New session', k_rail: 'View 1 to 7 (Chat, Files, Image Studio, Omnisearchy, EntityTube, Browser, Telegram)', k_pin: 'Pin sidebar', k_drawer: 'Toggle side panel', k_stop: 'Close / stop run', k_keys: 'This overview',
      nm_title: 'Name and identity', nm_origin: 'Origin', nm_meaning: 'Meaning', nm_self: 'How he sees himself', nm_id: 'Entity id', nm_copy_id: 'Copy id', nm_alias: 'Answers to', nm_since: 'Chosen since', nm_badge: 'Name of Machine God', nm_lang: 'Language of the meaning',
      tab_enc: 'Encounters', enc_last: 'last seen', enc_msgs: 'messages', enc_back: 'Back', enc_events: 'Timeline', enc_first: 'first seen', enc_err: 'Profile unavailable: ', a_name: 'Show name', a_enc: 'Encounters'
    }
  };
  var LANG = lsGet('mgdesk.lang') === 'en' ? 'en' : 'de';
  function t(k, a) { var s = I18N[LANG][k]; if (s == null) s = I18N.de[k]; if (s == null) s = k; return a == null ? s : s.replace('{0}', a); }
  function applyI18n() {
    document.documentElement.lang = LANG;
    document.querySelectorAll('[data-i18n]').forEach(function (n) { n.textContent = t(n.getAttribute('data-i18n')); });
    document.querySelectorAll('[data-i18n-ph]').forEach(function (n) { n.placeholder = t(n.getAttribute('data-i18n-ph')); });
    document.querySelectorAll('[data-i18n-title]').forEach(function (n) { var s = t(n.getAttribute('data-i18n-title')); n.title = s; n.setAttribute('aria-label', s); });
    document.querySelectorAll('[data-i18n-aria]').forEach(function (n) { n.setAttribute('aria-label', t(n.getAttribute('data-i18n-aria'))); });
  }

  var store;
  try { store = createStore(window.localStorage, 'mgdesk.v1'); } catch (e) { store = createStore(null, 'mgdesk.v1'); }

  var runs = {};           // session id -> {job, after, timer, t0, fails, polled}
  var pendingSend = {};    // session id -> true while POST /api/chat/send is in flight
  var openTools = {};      // "<sid>:<index>" -> true (expanded tool cards)
  var seen = {};           // "<sid>|<key>" -> true once a message node was built (enter animation only for new ones)
  var stick = true;        // auto-scroll to bottom
  var curId = null;        // session shown
  var lastSent = '';
  var view = 'chat';
  var classicPort = (document.querySelector('meta[name="mgd-gui-port"]') || {}).content || '';
  var errors = {};         // session id -> {text, retry}
  var body = document.body;

  /* ---------- icons: PNG from /ui-assets when present (probed once), inline SVG always as fallback ---------- */
  var ICO = {
    // hand-drawn duotone set. class f = outline + soft fill; class a = the part that moves on hover (rules: ".ic" block in shell.html)
    chat: '<path class="f" d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H11l-4.5 4v-4A2.5 2.5 0 0 1 4 13.5z"/><g stroke-width="2.5"><path class="a a-bounce" d="M8.5 10h.01"/><path class="a a-bounce" d="M12 10h.01"/><path class="a a-bounce" d="M15.5 10h.01"/></g>',
    files: '<path d="M3.5 8.4V6.5a2 2 0 0 1 2-2h3.3l2 2.2h7.7a2 2 0 0 1 2 2v.2"/><path class="f" d="M2.6 10.8a1.6 1.6 0 0 1 1.6-1.9h15.6a1.6 1.6 0 0 1 1.6 1.9l-1.1 6.6a2 2 0 0 1-2 1.7H5.7a2 2 0 0 1-2-1.7z"/><path class="a a-pulse" d="M9 14h6"/>',
    'image-studio': '<rect class="f" x="3.5" y="5" width="17" height="14.5" rx="3"/><path d="M4.3 16.8l4.2-4.2 3.2 3 2.6-2.3 5.6 4.8"/><path class="f a a-twinkle" stroke-width="1.3" d="M16.2 6.6l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z"/>',
    devices: '<rect class="f" x="2.8" y="5.5" width="12.4" height="8.6" rx="1.6"/><path d="M1.5 17.6h12.6"/><rect class="f" x="16.8" y="8.4" width="5.2" height="10.8" rx="1.5"/><path class="a a-blink" stroke-width="2.2" d="M19.4 16.4h.01"/>',
    loop: '<path class="f" d="M5.2 12a6.8 6.8 0 0 1 11.6-4.8L19 9.4"/><path d="M19.2 5.4v4h-4"/><path class="f" d="M18.8 12a6.8 6.8 0 0 1-11.6 4.8L5 14.6"/><path d="M4.8 18.6v-4h4"/><circle class="a a-pulse" cx="12" cy="12" r="1.7"/>',
    brain: '<path class="f" d="M12 5.3c-1.2-1.3-3.6-1.2-4.6.3-1.9.2-3 2-2.4 3.7-1.3 1-1.4 3-.3 4.2-.5 1.8.7 3.6 2.6 3.7.8 1.6 3.3 2 4.7.6z"/><path class="f" d="M12 5.3c1.2-1.3 3.6-1.2 4.6.3 1.9.2 3 2 2.4 3.7 1.3 1 1.4 3 .3 4.2.5 1.8-.7 3.6-2.6 3.7-.8 1.6-3.3 2-4.7.6z"/><path class="a a-pulse" stroke-width="1.5" d="M8.4 10.2c1 .2 1.7.9 1.8 1.9M15.6 10.2c-1 .2-1.7.9-1.8 1.9M8.9 14.9c.8-.1 1.4-.6 1.6-1.3M15.1 14.9c-.8-.1-1.4-.6-1.6-1.3"/>',
    terminal: '<rect class="f" x="3" y="4.5" width="18" height="15" rx="3"/><path d="M7 10.2l3 2.4-3 2.4"/><path class="a a-blink" d="M12.5 15H17"/>',
    wartung: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.8-3.8a6 6 0 0 1-7.9 7.9l-6.9 6.9a2.1 2.1 0 0 1-3-3l6.9-6.9a6 6 0 0 1 7.9-7.9z"/>',
    settings: '<path d="M4 7h7.8M18.2 7H20M4 17h1.8M12.2 17H20"/><circle class="f a a-slide" style="--dx:-2.5px" cx="15" cy="7" r="2.6"/><circle class="f a a-slide" style="--dx:2.5px" cx="9" cy="17" r="2.6"/>',
    mic: '<rect class="f" x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6"/>',
    search: '<circle class="f" cx="11" cy="11" r="6.2"/><path stroke-width="2.2" d="M20 20l-4.3-4.3"/><path class="a a-pulse" stroke-width="1.5" d="M8.2 10.4a3 3 0 0 1 2.2-2.2"/>',
    chrome: '<circle class="f" cx="12" cy="12" r="8.6"/><circle class="a a-pulse" cx="12" cy="12" r="3.4"/><path class="a" d="M12 8.6h8M8.7 14.4 4.7 7.5M15.3 14.4 11.3 21"/>',
    telegram: '<path class="f" d="M21 4 3 11.2l5.6 2.1L10.5 20l3.1-4.2 4.6 3.4z"/><path class="a a-pulse" d="M8.6 13.3 21 4"/>',
    whatsapp: '<path class="f" d="M12 3.5a8.5 8.5 0 0 0-7.3 12.8L3.6 20.4l4.2-1.1A8.5 8.5 0 1 0 12 3.5z"/><path class="a a-pulse" d="M9 9.2c.3 2.6 2.8 5.1 5.8 5.8"/>',
    tube: '<rect class="f" x="3" y="5.5" width="18" height="13" rx="4"/><path class="a a-pulse" d="M10.2 9.4v5.2l4.6-2.6z"/>',
    android: '<rect class="f" x="7" y="2.8" width="10" height="18.4" rx="2.6"/><path d="M10.6 5.6h2.8"/><circle class="a a-pulse" cx="12" cy="18" r=".9"/>',
    send: '<path d="M12 19V5M6 11l6-6 6 6"/>',
    theme: '<circle cx="12" cy="12" r="4.2"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>',
    drawer: '<rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M14.5 4.5v15"/>',
    plus: '<path d="M12 5v14M5 12h14"/>', trash: '<path d="M4 7h16M9 7V4.5h6V7M6.5 7l.8 12h9.4l.8-12"/>', pen: '<path d="M4 20l1-4.5L16.5 4l3.5 3.5L8.5 19z"/>',
    pool: '<circle cx="6" cy="6" r="2.3"/><circle cx="18" cy="6" r="2.3"/><circle cx="6" cy="18" r="2.3"/><circle cx="18" cy="18" r="2.3"/><circle class="f" cx="12" cy="12" r="3.4"/><path d="M7.7 7.7 9.6 9.6M16.3 7.7l-1.9 1.9M7.7 16.3l1.9-1.9M16.3 16.3l-1.9-1.9"/>',
    pin: '<path d="M9 4h6l-1 6 3 3H7l3-3zM12 13v7"/>', attach: '<path d="M20 11l-8 8a5 5 0 0 1-7-7l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7L10 16.5a1.7 1.7 0 0 1-2.4-2.4L15 6.7"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>', copy: '<rect x="8" y="8" width="11" height="11" rx="2.5"/><path d="M5 15V6.5A2.5 2.5 0 0 1 7.5 4H16"/>', menu: '<path d="M4 7h16M4 12h16M4 17h16"/>', chev: '<path d="M9 5l7 7-7 7"/>'
  };
  // each main icon has its own two-colour gradient (defs are injected once into the hidden svg next to #mgG)
  var GRAD = { chat: ['#b79cff', '#ff7ac0'], files: ['#ffc94d', '#ff7a6b'], 'image-studio': ['#ff7ac0', '#ffa24d'], devices: ['#3ddcff', '#8c9bff'], brain: ['#f08cff', '#9a6bff'], pool: ['#5dffb0', '#3ddcff'], loop: ['#ff7ac0', '#ff4d5e'], terminal: ['#5cf0a0', '#3ddcff'], settings: ['#9ccbff', '#cdb8ff'], search: ['#3ddcff', '#b79cff'], mic: ['#ff4d5e', '#ffc94d'], tube: ['#ff4d5e', '#ff7ac0'], chrome: ['#ffc94d', '#ff4d5e'], telegram: ['#3ddcff', '#5c8bff'], whatsapp: ['#5cf0a0', '#2fd37a'], android: ['#5cf0a0', '#3ddcff'], wartung: ['#5cf0a0', '#ffc94d'] };
  (function () {
    var d = document.getElementById('mgG'), h = '';
    Object.keys(GRAD).forEach(function (n) { h += '<linearGradient id="ig-' + n + '" gradientUnits="userSpaceOnUse" x1="3" y1="3" x2="21" y2="21"><stop offset="0" stop-color="' + GRAD[n][0] + '"/><stop offset="1" stop-color="' + GRAD[n][1] + '"/></linearGradient>'; });
    if (d) d.parentNode.insertAdjacentHTML('beforeend', h);
  })();
  function svgStr(name, size, grad) {
    var g = grad && GRAD[name] ? 'url(#ig-' + name + ')' : '', body = ICO[name] || '';
    if (g) body = body.replace(/class="f/g, 'fill="' + g + '" fill-opacity=".2" class="f');
    return '<svg' + (g ? ' class="g"' : '') + ' viewBox="0 0 24 24" width="' + size + '" height="' + size + '" fill="none" stroke="' + (g || 'currentColor') + '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + body + '</svg>';
  }
  function icon(name, size, plain) {
    var w = el('span', 'ic'); w.innerHTML = svgStr(name, size || 24, !plain); // static trusted markup
    w.style.setProperty('--is', (size || 24) + 'px');
    if (!plain && GRAD[name]) { w.style.setProperty('--g1', GRAD[name][0]); w.style.setProperty('--g2', GRAD[name][1]); }
    return w;
  }
  function probeAssets() { /* das Skelett aus dem Intro ist das Emblem: kein Bild-Tausch mehr */ }
  var LOGO = '<svg viewBox="0 0 48 48" width="100%" height="100%" fill="none" stroke="url(#mgG)" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true" focusable="false"><path d="M16 5h16l7 7v16l-7 9H16l-7-9V12z"/><path d="M12 15h24M17 15v-3M22 15v-3M27 15v-3M32 15v-3"/><path d="M4 22h5M39 22h5M5 29h4M39 29h4"/><path d="M18 32h12"/><path d="M17 37v6h14v-6"/><circle cx="18" cy="24" r="3" style="fill:var(--accent-b);stroke:none"/><circle cx="30" cy="24" r="3" style="fill:var(--accent-b);stroke:none"/></svg>';

  /* ---------- api ---------- */
  function api(path, opt) {
    opt = opt || {};
    var h = {}, bodyTxt;
    if (opt.post) { h['X-MGD'] = '1'; if (opt.body !== undefined) { h['Content-Type'] = 'application/json'; bodyTxt = JSON.stringify(opt.body); } }
    return fetch(path, { method: opt.post ? 'POST' : 'GET', headers: h, body: bodyTxt, cache: 'no-store' }).then(function (r) {
      return r.text().then(function (tx) {
        var j; try { j = JSON.parse(tx); } catch (e) { j = { error: (tx || '').slice(0, 200) || ('HTTP ' + r.status) }; }
        if (!r.ok && !j.error) j.error = 'HTTP ' + r.status;
        return j;
      });
    }).catch(function () { return { error: t('net_error') }; });
  }

  /* ---------- helpers ---------- */
  function ago(ts) {
    var s = Math.max(0, (Date.now() - ts) / 1000);
    if (s < 45) return t('now');
    if (s < 3600) return Math.round(s / 60) + 'm';
    if (s < 86400) return Math.round(s / 3600) + 'h';
    return Math.round(s / 86400) + 'd';
  }
  function toast(msg, o) {
    o = o || {};
    var box = $('#toasts'), n = el('div', 'toast'); n.appendChild(el('span', null, msg));
    var kill = function () { if (!n.parentNode) return; n.classList.add('out'); setTimeout(function () { if (n.parentNode) n.remove(); }, 260); };
    if (o.action) { var b = el('button', null, o.action.label); b.type = 'button'; b.onclick = function () { o.action.fn(); kill(); }; n.appendChild(b); }
    box.appendChild(n); while (box.children.length > 3) box.firstChild.remove();
    setTimeout(kill, o.ms || 2600);
  }
  function activeId() { var a = store.getActive(); return a && typeof a === 'object' ? a.id : a; }
  function sess(id) { return id ? store.get(id) : null; }
  function isRunning(id) { return !!runs[id]; }
  function isBusy(id) { return !!runs[id] || !!pendingSend[id]; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  /* ---------- theme ---------- */
  function curTheme() { return document.documentElement.getAttribute('data-theme') === 'dusk' ? 'dusk' : 'dark'; }
  function setTheme(m, persist) {
    m = m === 'dusk' ? 'dusk' : 'dark';
    document.documentElement.setAttribute('data-theme', m);
    if (persist !== false) lsSet('mgdesk.theme', m);
    var mt = document.querySelector('meta[name="theme-color"]'); if (mt) mt.content = m === 'dusk' ? '#2a2540' : '#15131f';
    if ($('#p-set').classList.contains('on')) renderSettings();
  }
  function toggleTheme() { setTheme(curTheme() === 'dark' ? 'dusk' : 'dark'); } // default dark; prefers-color-scheme is ignored on purpose
  function setLang(l) {
    LANG = l === 'en' ? 'en' : 'de'; lsSet('mgdesk.lang', LANG);
    applyI18n(); buildRail(); buildTabs(); renderAll(false); renderStatus(); renderSettings(); renderName(); if (nmOpen()) closeNameCard(); if (pal) pal.refresh();
    $('#conLbl').textContent = conLabel ? t('classic_view', t(conLabel)) : '';
  }

  /* ---------- banner: collapses after 30 s at the latest or on the first message; emblem click re-expands ---------- */
  var bannerFirst = false;   // set by startUi: that arm is measured from page load (performance.now() = ms since navigation start), whatever the intro took
  var banner_ = P.createBannerTimer({
    ms: 30000,
    setTimeout: function (fn, ms) { var d = bannerFirst ? Math.max(0, ms - performance.now()) : ms; bannerFirst = false; return setTimeout(fn, d); },
    onChange: function (s) { body.classList.toggle('hdr-min', s === 'collapsed'); $('#emblem').setAttribute('aria-expanded', s === 'expanded' ? 'true' : 'false'); }
  });

  /* ---------- rail ---------- */
  var VIEWS = [
    { id: 'chat', icon: 'chat', k: 'nav_chat', kind: 'chat', kw: 'chat gespräch unterhaltung' },
    { id: 'files', icon: 'files', k: 'nav_files', kind: 'mod', kw: 'files dateien ordner', native: 'files' },
    { id: 'img', icon: 'image-studio', k: 'nav_img', kind: 'mod', kw: 'image studio bild photoshop ki bearbeiten', src: function () { return '/classic/#mod=studio'; } },
    { id: 'search', icon: 'search', k: 'nav_search', kind: 'mod', kw: 'omnisearchy suche search google web', native: true },
    { id: 'tube', icon: 'tube', k: 'nav_tube', kind: 'mod', kw: 'entitytube video tube youtube', src: function () { return location.protocol + '//' + location.hostname + ':8872/'; } },
    { id: 'chrome', icon: 'chrome', k: 'nav_chrome', kind: 'launch', kw: 'browser chrome internet web seite cookies' },   // own app window on the desktop, not inside the VM GUI
    { id: 'telegram', icon: 'telegram', k: 'nav_tg', kind: 'mod', kw: 'telegram bot bridge botfather einrichten setup', native: 'tg' },
    { id: 'whatsapp', icon: 'whatsapp', k: 'nav_wa', kind: 'mod', kw: 'whatsapp verknuepfen link qr einrichten setup', native: 'wa' },
    { id: 'android', icon: 'android', k: 'nav_android', kind: 'mod', kw: 'android werkbank workbench phone handy app entwickler', src: function () { return '/classic/#mod=android'; } },
    { id: 'pool', icon: 'pool', k: 'nav_pool', kind: 'mod', kw: 'pool brain pool-gehirn omnipool omni brain api keys schluessel modelle models free', src: function () { return location.protocol + '//' + location.hostname + ':8799/'; } },
    { id: 'dev', icon: 'devices', k: 'nav_dev', kind: 'mod', kw: 'devices geräte handy kamera mikrofon retina freigeben', native: 'dev' },
    { id: 'brain', icon: 'brain', k: 'nav_brain', kind: 'tab', tab: 'org', kw: 'brain organs organe gehirn' },
    { id: 'loop', icon: 'loop', k: 'nav_loop', kind: 'tab', tab: 'loop', kw: 'loop reflexion reflection bewusstsein consciousness stream gedanke thought' },
    { id: 'set', icon: 'settings', k: 'nav_set', kind: 'tab', tab: 'set', kw: 'settings einstellungen' },
    { id: 'wartung', icon: 'wartung', k: 'nav_wartung', kind: 'mod', kw: 'wartung maintenance aufraeumen aufräumen cleanup clean cache platte disk speicher swap ram pflege health gesundheit', native: 'wartung' },
    { id: 'chromeset', icon: 'chrome', k: 'nav_chromeset', kind: 'mod', hidden: true, kw: 'browser cookies importieren standardbrowser desktop icon einrichten setup', native: 'chrome' }   // last on purpose: Alt+N indices of the rail stay
  ];
  var conLabel = '';
  function buildRail() {
    var nav = $('#railNav'); nav.textContent = '';
    VIEWS.forEach(function (v, i) {
      if (v.hidden) return;
      var b = el('button', 'rn fx'); b.type = 'button'; b.setAttribute('data-view', v.id);
      var ric = el('span', 'ric mag'), ig = icon(v.icon, 24); ric.appendChild(ig); b.appendChild(ric); b.style.setProperty('--g1', ig.style.getPropertyValue('--g1')); b.style.setProperty('--g2', ig.style.getPropertyValue('--g2'));
      b.appendChild(el('span', 'rl', t(v.k))); if (i < 9) b.appendChild(el('kbd', null, 'Alt ' + (i + 1)));
      b.title = t(v.k) + (i < 7 ? ' (Alt+' + (i + 1) + ')' : ''); b.setAttribute('aria-label', t(v.k));   // palette.js maps Alt+1..7 only
      b.onclick = function () { openView(v.id); };
      nav.appendChild(b);
    });
    markRail();
  }
  function markRail() {
    document.querySelectorAll('#railNav .rn').forEach(function (b) { var on = b.getAttribute('data-view') === view; b.classList.toggle('on', on); if (on) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
  }
  function openView(id) {
    var v = VIEWS.filter(function (x) { return x.id === id; })[0]; if (!v) return;
    body.classList.remove('rail-open');
    if (document.activeElement && document.activeElement.closest && document.activeElement.closest('#rail')) document.activeElement.blur();
    if (v.kind === 'chat') { closeMod(); view = 'chat'; closeDrawer(); $('#inp').focus(); markRail(); return; }
    if (id === 'chrome' && !chromeAsked) {   // first start of the browser: set it up first (default browser? import cookies?), once
      chromeAsked = true;
      fetch(location.protocol + '//' + location.hostname + ':8879/setup/chrome/state', { headers: { 'X-MGD': '1' } }).then(function (r) { return r.json(); }).then(function (s) { if (s && s.first_run_done === false) openView('chromeset'); }).catch(function () { /* bridge off: just open the browser */ });
    }
    if (v.kind === 'launch') {   // Machine God's Chrome is its own app (blue frame, red pointer): start or raise it, the desk stays where it is
      fetch(location.protocol + '//' + location.hostname + ':8879/setup/chrome/open', { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/json' }, body: '{}' })
        .then(function (r) { toast(t(r.ok ? 'chrome_opened' : 'chrome_fail')); }).catch(function () { toast(t('chrome_fail')); });
      return;
    }
    view = id;
    if (v.kind === 'mod') { closeDrawerQuiet(); openMod(v); markRail(); return; }
    closeMod();
    if (v.kind === 'tab') openDrawer(v.tab);
    else { conLabel = v.k; $('#conLbl').textContent = t('classic_view', t(v.k)); openDrawer('con'); }
    markRail();
  }

  /* ---------- Modul-Ansichten: ganze Buehne statt schmaler Konsole (Bildstudio, Omnisearchy, EntityTube, Android-Werkbank) ---------- */
  var modCache = {}, chromeAsked = false;
  window.addEventListener('mg-open-view', function (e) { openView(e.detail); });
  function closeDrawerQuiet() { if (drawerOpen()) { body.classList.remove('rp-open'); var d = $('#drawer'); d.setAttribute('inert', ''); d.setAttribute('aria-hidden', 'true'); $('#bRp').classList.remove('on'); } }
  function openMod(v) {
    var wk = $('#wk'), host = $('#wkBody'); body.classList.add('wk-open'); wk.removeAttribute('inert'); wk.setAttribute('aria-hidden', 'false');
    $('#wkLbl').textContent = t(v.k);
    Array.prototype.forEach.call(host.children, function (c) { c.style.display = c.getAttribute('data-mod') === v.id ? '' : 'none'; });
    var out = $('#wkOut'); var u = v.src ? v.src() : ''; out.href = u || '#'; out.style.display = u ? '' : 'none';
    if (modCache[v.id]) { var again = host.querySelector('[data-mod="' + v.id + '"]'); if (again && again.focus) try { again.focus(); } catch (e) { /* ignore */ } return; }
    var node;
    if (v.native === 'files') { node = filesPage(); }
    else if (v.native === 'wartung' && window.MGWartung) { node = el('div', 'wk-native'); window.MGWartung.mount(node, { lang: LANG }); }
    else if (v.native === 'dev' && window.MGDevices) { node = el('div', 'wk-native'); window.MGDevices.mount(node, { lang: LANG }); }
    else if ((v.native === 'tg' || v.native === 'wa' || v.native === 'chrome') && window.MGSetup) { node = el('div', 'wk-native'); window.MGSetup.mount(node, { kind: v.native, lang: LANG }); }
    else if (v.native && window.MGOmni) { node = el('div', 'wk-native'); window.MGOmni.mount(node, { lang: LANG, theme: 'dark', api: '/api/search' }); }
    else if (v.src) { node = document.createElement('iframe'); node.src = v.src(); node.title = t(v.k); node.setAttribute('allow', 'clipboard-read; clipboard-write; autoplay; fullscreen'); }
    else { node = el('div', 'wk-native note', t('none')); }
    node.setAttribute('data-mod', v.id); host.appendChild(node); modCache[v.id] = true;
  }
  function closeMod() {
    if (!body.classList.contains('wk-open')) return;
    body.classList.remove('wk-open'); var wk = $('#wk'); wk.setAttribute('inert', ''); wk.setAttribute('aria-hidden', 'true');
  }
  $('#wkBack').onclick = function () { openView('chat'); };

  /* ---------- sessions list (rail) ---------- */
  function renderList() {
    var box = $('#sess'), q = $('#q').value.trim();
    var items = q ? store.search(q) : store.list();
    box.textContent = '';
    if (!items.length) { box.appendChild(el('div', 'empty-list', q ? t('none') : t('no_sess'))); return; }
    items.sort(function (a, b) { return b.updated - a.updated; });
    items.forEach(function (s) {
      var row = el('div', 'si' + (s.id === curId ? ' on' : '')); row.setAttribute('role', 'listitem'); row.tabIndex = 0;
      if (isRunning(s.id)) row.appendChild(el('span', 'dot'));
      row.appendChild(el('span', 'tt', s.title));
      row.appendChild(el('span', 'tm', ago(s.updated)));
      var acts = el('span', 'acts');
      var rn = el('button', 'ib sm'); rn.type = 'button'; rn.setAttribute('aria-label', t('rename')); rn.title = t('rename'); rn.appendChild(icon('pen', 15, true));
      rn.onclick = function (e) { e.stopPropagation(); var tt = prompt(t('rename_prompt'), s.title); if (tt != null) { store.rename(s.id, tt); refresh(); } };
      var dl = el('button', 'ib sm'); dl.type = 'button'; dl.setAttribute('aria-label', t('del')); dl.title = t('del'); dl.appendChild(icon('trash', 15, true));
      dl.onclick = function (e) { e.stopPropagation(); removeSession(s.id); };
      acts.appendChild(rn); acts.appendChild(dl); row.appendChild(acts);
      row.onclick = function () { select(s.id); body.classList.remove('rail-open'); if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); };
      row.onkeydown = function (e) { if (e.key === 'Enter') select(s.id); };
      box.appendChild(row);
    });
  }
  function removeSession(id) {
    var snap = store.get(id); if (!snap) return;
    stopPoll(id, true); delete pendingSend[id];
    store.remove(id);
    var a = activeId();
    if (id === curId) { curId = a || null; if (!curId) { curId = store.create().id; } store.setActive(curId); }
    renderAll(true, true);
    toast(t('deleted'), { ms: 7000, action: { label: t('undo'), fn: function () { if (store.restore(snap)) { curId = snap.id; store.setActive(curId); renderAll(true, true); toast(t('restored')); } } } });
  }

  /* ---------- transcript ---------- */
  var col = $('#col'), tr = $('#tr');
  function nearBottom() { return tr.scrollHeight - tr.scrollTop - tr.clientHeight < 80; }
  function toBottom() { tr.scrollTop = tr.scrollHeight; stick = true; $('#jump').classList.remove('show'); }
  tr.addEventListener('scroll', function () { stick = nearBottom(); $('#jump').classList.toggle('show', !stick); });
  $('#jump').onclick = toBottom;

  function toolParts(text) {
    var m = /^(\S+)\s?([\s\S]*)$/.exec(text || '');
    var name = m ? m[1] : 'tool', args = m ? m[2] : '', sum = args;
    try {
      var o = JSON.parse(args);
      sum = o.command || o.file_path || o.path || o.pattern || o.url || o.query || o.description || Object.keys(o).map(function (k) { return k + '=' + String(o[k]).slice(0, 40); }).join(' ');
    } catch (e) { /* args are cut at ~200 chars by the server, so JSON often does not parse */ sum = args.replace(/^\{"?\w+"?:\s*"?/, ''); }
    return { name: name, args: args, sum: String(sum).replace(/\s+/g, ' ').slice(0, 140) };
  }
  function toolCard(sid, idx, m) {
    var p = toolParts(m.text), key = sid + ':' + idx;
    var c = el('div', 'tool' + (openTools[key] ? ' open' : ''));
    var b = el('button'); b.type = 'button'; b.setAttribute('aria-expanded', openTools[key] ? 'true' : 'false');
    var ch = icon('chev', 12, true); ch.classList.add('chev'); b.appendChild(ch);
    b.appendChild(el('span', 'nm', p.name)); b.appendChild(el('span', 'sm', p.sum));
    b.onclick = function () { openTools[key] = !openTools[key]; c.classList.toggle('open'); b.setAttribute('aria-expanded', openTools[key] ? 'true' : 'false'); };
    c.appendChild(b); c.appendChild(el('pre', null, p.args));
    return c;
  }
  function copyText(txt, btn) {
    if (!navigator.clipboard) { toast(t('copy_fail')); return; }
    navigator.clipboard.writeText(txt).then(function () { if (btn && btn.hasAttribute('data-copy')) { btn.textContent = t('copied'); setTimeout(function () { btn.textContent = t('copy'); }, 1400); } else toast(t('copied')); }, function () { toast(t('copy_fail')); });
  }
  var fcCache = {};   // message key -> true (already asked) ; one /api/filecards request per message
  function fcSize(n) { n = +n || 0; return n <= 0 ? '' : n < 1024 ? n + ' B' : n < 1048576 ? Math.round(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }
  function fcKey(m) { var s = m.text || '', h = 0; for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0; return curId + ':' + (m.ts || 0) + ':' + h; }
  function fcCardEl(c) {
    var d = el('div', 'fcard'), im = el('img', 'fc-th'); im.alt = ''; im.onerror = function () { im.style.display = 'none'; };
    im.src = '/api/filecards/thumb?path=' + encodeURIComponent(c.path);
    var nm = el('span', 'fc-n', c.name || String(c.path).split('/').pop()), sz = el('span', 'fc-s', [c.kind, fcSize(c.size != null ? c.size : c.bytes)].filter(Boolean).join(' · ')), msg = el('span', 'fc-m');
    var b = el('button', 'b sm', LANG !== 'en' ? 'Öffnen' : 'Open'); b.type = 'button';
    b.onclick = function () { msg.textContent = '…'; fetch('/api/filecards/open', { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ path: c.path }) }).then(function (r) { return r.text().then(function (tx) { var j; try { j = JSON.parse(tx); } catch (e) { j = null; } if (r.ok && j && j.url) { window.open(j.url, '_blank', 'noopener'); msg.textContent = ''; } else msg.textContent = (j && j.reason && /not reachable|refused/i.test(j.reason)) ? t('filebridge_down') : (j && j.reason) || t('filebridge_missing'); }); }).catch(function () { msg.textContent = t('filebridge_missing'); }); };
    [im, nm, sz, b, msg].forEach(function (x) { d.appendChild(x); }); return d;
  }
  function fcAttach(w, m) {   // cards for files that really exist (the guest asks the host files bridge); silent on any error
    if (m.role === 'user' || !m.text || m.text.length < 3) return;
    var k = fcKey(m), hit = fcCache[k];
    if (hit === 'pending') return;
    if (hit) { if (hit.length) { var bx = el('div', 'fcards'); hit.forEach(function (c) { bx.appendChild(fcCardEl(c)); }); w.appendChild(bx); } return; }   // re-render: cards from cache, no request
    fcCache[k] = 'pending';
    fetch('/api/filecards', { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ text: m.text }) })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { var cs = ((j && j.cards) || []).filter(function (c) { return c && c.path; }).slice(0, 6); fcCache[k] = cs.length ? cs : [];
        if (!cs.length) return; var box = el('div', 'fcards'); cs.forEach(function (c) { box.appendChild(fcCardEl(c)); }); w.appendChild(box); })
      .catch(function () { delete fcCache[k]; });
  }
  function bubble(m, streaming) {
    var w, d;
    if (m.role === 'user') { w = el('div', 'msg user'); d = el('div', 'b', m.text); w.appendChild(d); return w; }
    w = el('div', 'msg asst');
    var av = el('div', 'av'); av.innerHTML = LOGO; // static markup
    d = el('div', 'md' + (streaming ? ' streaming' : '')); d.innerHTML = mdRender(m.text);
    d.querySelectorAll('[data-copy]').forEach(function (b) { b.textContent = t('copy'); });
    w.appendChild(av); w.appendChild(d);
    var acts = el('div', 'macts'), cb = el('button', 'ib sm fx'); cb.type = 'button'; cb.title = t('copy'); cb.setAttribute('aria-label', t('copy')); cb.appendChild(icon('copy', 16, true));
    cb.onclick = function () { copyText(m.text, null); }; acts.appendChild(cb); w.appendChild(acts);
    if (!streaming) fcAttach(w, m);
    return w;
  }
  function skeleton() {
    var w = el('div', 'msg asst'); w.setAttribute('aria-hidden', 'true');
    var av = el('div', 'av'); av.innerHTML = LOGO; w.appendChild(av);
    var s = el('div', 'skel'); s.appendChild(el('i')); s.appendChild(el('i')); s.appendChild(el('i')); w.appendChild(s); return w;
  }
  function hero() {
    var h = el('div', 'hero'); var lg = el('div', 'lg'); lg.innerHTML = LOGO; h.appendChild(lg);
    h.appendChild(el('h1', null, t('hero_h'))); h.appendChild(el('p', null, t('hero_p')));
    var grid = el('div', 'starters');
    [['s1', 'brain'], ['s2', 'files'], ['s3', 'chat']].forEach(function (x) {
      var b = el('button', 'starter glass mag fx'); b.type = 'button';
      var ric = el('span', 'ric'); ric.appendChild(icon(x[1], 22, true)); b.appendChild(ric); b.appendChild(el('span', null, t(x[0])));
      b.onclick = function () { var i = $('#inp'); i.value = t(x[0]); autosize(); i.focus(); };
      grid.appendChild(b);
    });
    h.appendChild(grid); return h;
  }
  function banner(text, withRetry) {
    var b = el('div', 'banner'); b.setAttribute('role', 'alert'); b.appendChild(el('span', 'tx', text));
    if (withRetry) { var r = el('button', null, t('retry')); r.type = 'button'; r.onclick = function () { var e = errors[curId]; delete errors[curId]; if (e && e.retry) e.retry(); }; b.appendChild(r); }
    return b;
  }
  function workingNode() {
    var w = el('div', 'working'); w.appendChild(el('span', 'spin')); w.appendChild(el('span', null, t('working'))); var tt = el('span', null, ''); tt.id = 'elapsed'; w.appendChild(tt); return w;
  }
  // keyed reconcile: unchanged nodes stay in the DOM (keeps animations, selection and scroll), only new/changed ones are built
  function reconcile(list, quiet) {
    var i, it, cur, n, id, anim;
    function make(item) {
      id = curId + '|' + item.k; anim = !quiet && !seen[id]; seen[id] = true;
      var node = item.build(); node.setAttribute('data-k', item.k); node.setAttribute('data-sig', item.sig);
      return { node: node, anim: anim };
    }
    for (i = 0; i < list.length; i++) {
      it = list[i]; cur = col.children[i];
      if (cur && cur.getAttribute('data-k') === it.k) {
        if (cur.getAttribute('data-sig') !== it.sig) { n = make(it).node; cur.replaceWith(n); }
      } else {
        var r = make(it); if (r.anim && r.node.classList.contains('msg')) r.node.classList.add('enter');
        if (cur) col.insertBefore(r.node, cur); else col.appendChild(r.node);
      }
    }
    while (col.children.length > list.length) col.lastChild.remove();
  }
  function renderTranscript(quiet) {
    var s = sess(curId);
    if (!s) { col.textContent = ''; return; }
    var run = isRunning(curId), busy = isBusy(curId), list = [], last = s.msgs.length - 1;
    if (!s.msgs.length && !busy && !errors[curId]) list.push({ k: 'hero', sig: LANG, build: hero });
    s.msgs.forEach(function (m, i) {
      var k = 'm' + m.ts + '.' + i;
      if (m.role === 'tool') list.push({ k: k, sig: 't' + (openTools[s.id + ':' + i] ? 1 : 0) + m.text.length + LANG, build: function () { return toolCard(s.id, i, m); } });
      else if (m.role === 'error') list.push({ k: k, sig: 'e' + m.text.length, build: function () { return banner(m.text, false); } });
      else { var streaming = run && i === last && m.role === 'assistant'; list.push({ k: k, sig: m.role.charAt(0) + m.text.length + (streaming ? 's' : '') + LANG, build: function () { return bubble(m, streaming); } }); }
    });
    var polled = runs[curId] && runs[curId].polled;
    if (pendingSend[curId] || (run && !polled)) list.push({ k: 'skel', sig: '1', build: skeleton });
    else if (run && !(last >= 0 && s.msgs[last].role === 'assistant')) list.push({ k: 'working', sig: LANG, build: workingNode });
    if (errors[curId]) list.push({ k: 'err', sig: errors[curId].text + LANG, build: function () { return banner(errors[curId].text, true); } });
    reconcile(list, quiet);
    tickElapsed();
    tr.setAttribute('aria-busy', busy ? 'true' : 'false');
    if (stick) toBottom();
  }
  function tickElapsed() {
    var e = $('#elapsed'), r = runs[curId];
    if (e && r) e.textContent = Math.round((Date.now() - r.t0) / 1000) + ' s';
  }
  setInterval(function () { tickElapsed(); renderListTimes(); }, 1000);
  var lastListT = 0;
  function renderListTimes() {
    if (Date.now() - lastListT > 30000 && !document.hidden && !document.querySelector('.ttl-in')) {
      lastListT = Date.now();
      renderList();
    }
  }
  window.addEventListener('focus', function () { if (!document.hidden) renderList(); });

  /* ---------- header / composer state ---------- */
  function pollFails() { var m = 0; Object.keys(runs).forEach(function (k) { m = Math.max(m, runs[k].fails || 0); }); return m; }
  var stKind = 'online';
  function renderStatus() {
    var kind = P.statusKind({ auth: authState, busy: Object.keys(runs).length > 0 || Object.keys(pendingSend).length > 0, fails: pollFails() });
    var a = authState, st = $('#status'), m = $('#stLab').getAttribute('data-model') || '';
    var omniDown = a && !a.error && a.effective === 'omni' && a.omnibrain_ok === false;
    var txt = { conn: t('st_conn'), online: t('st_online'), think: t('st_think'), offline: omniDown ? t('st_off_omni') : t('st_off') }[kind];
    stKind = kind; st.className = 'status ' + kind; $('#stLab').textContent = txt;
    var det = a && !a.error ? (a.effective === 'omni' ? 'Omni Brain' : 'Subscription') + (m ? ' · ' + m : '') : (a && a.error ? a.error : '');
    st.title = det; $('#hint').textContent = omniDown ? t('omni_down') : '';
  }
  function renderBar() {
    var s = sess(curId), run = isRunning(curId), wait = !run && !!pendingSend[curId];
    $('#ttl').textContent = s ? s.title : '';
    var ch = $('#chip'); ch.textContent = run ? (runs[curId].queued ? t('queued') : t('work')) : t('idle'); ch.className = 'chip' + (run ? ' work' : '');
    var b = $('#bSend');
    b.classList.toggle('stop', run); b.classList.toggle('wait', wait);
    b.title = run ? t('t_stop') : t('t_send'); b.setAttribute('aria-label', run ? t('stop') : t('send'));
    b.disabled = wait || (!run && !$('#inp').value.trim() && !(att && att.has()));
    renderStatus(); renderActivity();
  }
  function renderAll(scroll, quiet) { renderList(); renderBar(); renderTranscript(quiet); if (scroll) toBottom(); }
  function refresh() { renderList(); renderBar(); }
  function autosize() {
    var i = $('#inp'); i.style.height = 'auto'; i.style.height = Math.min(216, i.scrollHeight) + 'px';
    $('#bSend').disabled = !!pendingSend[curId] || (!isRunning(curId) && !i.value.trim() && !(att && att.has()));
  }

  function select(id) {
    if (!sess(id)) return;
    curId = id; store.setActive(id); stick = true; renderAll(true, true); $('#inp').focus();
  }
  function newSession() {
    var cur = sess(curId);
    if (cur && !cur.msgs.length && !isBusy(curId)) { $('#inp').focus(); return; } // reuse the empty one
    var s = store.create(); curId = s.id; stick = true; renderAll(true, true); $('#inp').focus();
  }

  /* ---------- run loop ---------- */
  function startPoll(id, job, after) {
    stopPoll(id, false);
    runs[id] = { job: job, after: after || 0, t0: Date.now(), fails: 0, queued: false, timer: null, polled: false };
    store.setJob(id, job);
    schedule(id, 100);
    if (id === curId) { renderBar(); renderTranscript(); }
    renderList();
  }
  function stopPoll(id, silent) {
    var r = runs[id]; if (!r) return;
    clearTimeout(r.timer); delete runs[id];
    if (!silent) { store.setJob(id, null); }
  }
  function schedule(id, ms) { var r = runs[id]; if (r) r.timer = setTimeout(function () { poll(id); }, ms); }
  function finish(id, err) {
    stopPoll(id, false);
    if (err) errors[id] = { text: err, retry: function () { sendText(lastSent, id); } };
    if (id === curId) { renderBar(); renderTranscript(); }
    renderList(); renderStatus();
  }
  function poll(id) {
    var r = runs[id]; if (!r) return;
    api('/api/chat/poll?job=' + encodeURIComponent(r.job) + '&after=' + r.after).then(function (d) {
      if (runs[id] !== r) return; // replaced or stopped meanwhile
      if (d.error) {
        r.fails++; renderStatus();
        if (/unknown job|not found|no such/i.test(d.error) || r.fails > 8) return finish(id, t('lost') + d.error);
        return schedule(id, 1500);
      }
      var firstPoll = !r.polled; r.fails = 0; r.polled = true; r.queued = d.state === 'queued';
      var evs = d.events || [], changed = false;
      evs.forEach(function (e) {
        if (e.kind === 'text') { store.appendToLast(id, e.text); changed = true; }
        else if (e.kind === 'tool') { store.addMsg(id, { role: 'tool', text: e.text }); changed = true; }
        else if (e.kind === 'result') {
          var s = sess(id), last = s && s.msgs[s.msgs.length - 1];
          // the final answer repeats the last text block: show it only if it is new
          if (!(last && last.role === 'assistant' && String(last.text).replace(/\s+/g, '') === String(e.text).replace(/\s+/g, ''))) { store.addMsg(id, { role: 'assistant', text: e.text }); changed = true; }
        }
      });
      if (typeof d.next === 'number') r.after = d.next;
      if ((changed || firstPoll) && id === curId) renderTranscript();
      if (changed) renderActivity();
      renderBarSoft(id);
      if (d.done || /^(done|cancelled|error|timeout)$/.test(d.state || '')) {
        var msg = d.state === 'error' ? t('run_failed') + (d.detail ? ': ' + d.detail : '.') : d.state === 'timeout' ? t('run_timeout') : null;
        if (d.state === 'cancelled') store.addMsg(id, { role: 'error', text: t('run_stopped') });
        return finish(id, msg);
      }
      schedule(id, 600);
    });
  }
  function renderBarSoft(id) { if (id === curId) renderBar(); }

  function sendFailed(id, text, d) {
    delete pendingSend[id];
    errors[id] = { text: d.error || t('no_job'), retry: function () { retrySend(text, id); } };
    if (id === curId) { renderBar(); renderTranscript(); } renderStatus();
  }
  function sendText(text, id) {
    text = (text || '').trim(); if (!text) return;
    id = id || curId;
    if (isBusy(id)) { toast(t('busy_stop')); return; }
    lastSent = text; delete errors[id];
    store.addMsg(id, { role: 'user', text: text });
    banner_.userMessage();
    pendingSend[id] = true;
    if (id === curId) { stick = true; renderAll(true); }
    api('/api/chat/send', { post: true, body: { text: text, conv: id } }).then(function (d) {
      if (d.error || !d.job) return sendFailed(id, text, d);
      delete pendingSend[id];
      startPoll(id, d.job, 0);
      if (d.queued && runs[id]) runs[id].queued = true;
      renderBar();
    });
  }
  // retry without adding the user message a second time
  function retrySend(text, id) {
    pendingSend[id] = true; if (id === curId) renderTranscript();
    api('/api/chat/send', { post: true, body: { text: text, conv: id } }).then(function (d) {
      if (d.error || !d.job) return sendFailed(id, text, d);
      delete pendingSend[id];
      startPoll(id, d.job, 0);
    });
  }
  function stopRun() {
    var r = runs[curId]; if (!r) return;
    api('/api/chat/cancel', { post: true, body: { job: r.job } }).then(function (d) { if (d.error) toast(d.error); });
  }
  function onSend() {
    if (isRunning(curId)) return stopRun(); var i = $('#inp'), tx = i.value;
    if (att && att.busy()) { toast(att.busyText()); return; }
    if (!tx.trim() && !(att && att.has())) return;
    if (att) tx = att.take(tx);
    i.value = ''; autosize(); sendText(tx);
  }

  /* ---------- models / auth ---------- */
  function loadModels() {
    api('/api/models').then(function (d) {
      var sel = $('#mdl'); sel.textContent = '';
      if (d.error || !d.groups) { sel.appendChild(new Option(t('model_na'), '')); sel.disabled = true; return; }
      d.groups.forEach(function (g) {
        var og = document.createElement('optgroup'); og.label = g.group;
        (g.models || []).forEach(function (m) { var o = new Option(m.id + (m.usable === false ? ' (n/a)' : ''), m.id); o.disabled = m.usable === false; og.appendChild(o); });
        sel.appendChild(og);
      });
      sel.value = d.current; sel.disabled = false; $('#stLab').setAttribute('data-model', d.current); renderStatus();
    });
  }
  $('#mdl').onchange = function () {
    var v = this.value;
    api('/api/model?set=' + encodeURIComponent(v), { post: true }).then(function (d) { if (d.error) toast(d.error); else { toast(t('model_set', v)); $('#stLab').setAttribute('data-model', v); renderStatus(); } });
  };
  var authState = null;
  function loadAuth() {
    api('/api/auth').then(function (d) { authState = d.error ? { error: d.error } : d; renderStatus(); });
  }

  /* ---------- right drawer ---------- */
  var encOk = false;     // /api/name/peers answered with a non-empty list
  function tabList() {
    var l = [{ id: 'act', k: 'tab_act' }, { id: 'org', k: 'tab_org' }, { id: 'loop', k: 'tab_loop' }];   // Konsole removed (Gabriel 2026-12-15: the old black UI is history)
    if (encOk) l.push({ id: 'enc', k: 'tab_enc' });
    l.push({ id: 'voice', k: 'tab_voice' }); l.push({ id: 'set', k: 'tab_set' }); return l;
  }
  var curTab = 'act';
  function buildTabs() {
    var box = $('#dtabs'); box.textContent = '';
    tabList().forEach(function (x) {
      var b = el('button', 'fx', t(x.k)); b.type = 'button'; b.setAttribute('role', 'tab'); b.setAttribute('data-t', x.id); b.setAttribute('aria-selected', x.id === curTab ? 'true' : 'false'); if (x.id === curTab) b.className = 'fx on';
      b.onclick = function () { openTab(x.id, true); }; box.appendChild(b);
    });
  }
  function drawerOpen() { return body.classList.contains('rp-open'); }
  function renderActivity() {
    var p = $('#p-act'); if (!drawerOpen()) return;
    var s = sess(curId); p.textContent = '';
    var tools = s ? s.msgs.filter(function (m) { return m.role === 'tool'; }).reverse() : [];
    if (!tools.length) { p.appendChild(el('div', 'note', t('no_tools'))); return; }
    tools.forEach(function (m) {
      var tp = toolParts(m.text), a = el('div', 'act'), h = el('div', 'h');
      var loc = LANG === 'de' ? 'de-AT' : undefined;
      h.appendChild(el('span', 'n', tp.name)); h.appendChild(el('span', null, new Date(m.ts).toLocaleTimeString(loc)));
      a.appendChild(h); a.appendChild(el('div', 'd', tp.sum)); p.appendChild(a);
    });
  }
  function kvRows(box, o, prefix) {
    Object.keys(o).forEach(function (k) {
      var v = o[k];
      if (v && typeof v === 'object' && !Array.isArray(v)) { box.appendChild(el('div', 'sec', prefix + k)); kvRows(box, v, ''); }
      else { box.appendChild(el('div', 'k', window.MGVocab ? window.MGVocab.rewrite(k, LANG) : k)); box.appendChild(el('div', 'v', Array.isArray(v) ? (v.length ? v.join(', ') : '[]') : String(v))); }
    });
  }
  function loadOrgans() {
    if (!drawerOpen() || !$('#p-org').classList.contains('on')) return;
    if (window.MGBrain) { window.MGBrain.render($('#p-org'), api, LANG); return; }
    api('/api/gwt/status').then(function (d) {
      var p = $('#p-org'); p.textContent = '';
      if (d.error) { p.appendChild(el('div', 'note', t('org_unavail') + d.error)); return; }
      var g = el('div', 'kv'); kvRows(g, d, ''); p.appendChild(g);
    });
  }
  function filesPage() {   // no old console: open a file by path; new files from Machine God arrive as cards in the chat
    var de = LANG !== 'en', w = el('div', 'wk-native'), b = el('div', 'dv'), i = el('div', 'dv-in'), row = el('div', 'dv-row'), inp = el('input'), go = el('button', 'b pri', de ? 'Öffnen' : 'Open'), msg = el('div', 'dv-msg');
    i.appendChild(el('h2', null, de ? 'Dateien' : 'Files')); i.appendChild(el('p', 'dv-sub', de ? 'Sag Machine God im Chat, welche Datei er anlegen oder umwandeln soll; fertige Dateien erscheinen dort als Karte. Hier öffnest du eine Datei direkt über ihren Pfad.' : 'Ask Machine God in the chat to create or convert a file; finished files appear there as a card. Here you open a file directly by its path.'));
    inp.placeholder = '~/Schreibtisch/datei.pdf'; go.type = 'button';
    go.onclick = function () {
      var v = inp.value.trim(); if (!v) return; msg.textContent = '…';
      fetch('/api/filecards/open', { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ path: v }) })
        .then(function (r) {
          return r.text().then(function (tx) {
            var d; try { d = JSON.parse(tx); } catch (e) { d = null; }
            if (!r.ok) {
              if (d && d.reason) {
                var re = String(d.reason).toLowerCase();
                if (re.includes('not reachable') || re.includes('refused')) {
                  msg.className = 'dv-msg err'; msg.textContent = t('filebridge_down');
                } else {
                  msg.className = 'dv-msg err'; msg.textContent = d.reason;
                }
                return;
              }
              if (r.status === 404 || !d) { msg.className = 'dv-msg err'; msg.textContent = t('filebridge_missing'); return; }
              msg.className = 'dv-msg err'; msg.textContent = d && d.error ? d.error : ('HTTP ' + r.status);
              return;
            }
            if (d && d.url) { window.open(d.url, '_blank', 'noopener'); msg.textContent = ''; }
            else { msg.className = 'dv-msg err'; msg.textContent = d && (d.reason || d.error) ? (d.reason || d.error) : '?'; }
          });
        })
        .catch(function (e) {
          msg.className = 'dv-msg err'; msg.textContent = t('filebridge_missing');
        });
    };
    inp.onkeydown = function (e) { if (e.key === 'Enter') go.onclick(); };
    row.appendChild(inp); row.appendChild(go); i.appendChild(row); i.appendChild(msg); b.appendChild(i); w.appendChild(b);
    if (window.MGDevices) window.MGDevices.css(document);
    return w;
  }
  /* ---------- Loop: Reflexionen + Protokoll des Daemons (/api/cdaemon, /api/cdaemon/stream) ---------- */
  var loopKind = 'reflection', loopSig = '', loopOpen = {};
  function agoS(ts) { var d = Math.max(0, Date.now() / 1000 - ts); return d < 60 ? Math.round(d) + ' s' : d < 3600 ? Math.round(d / 60) + ' min' : d < 86400 ? Math.round(d / 3600) + ' h' : Math.round(d / 86400) + ' d'; }
  function renderLoop() {
    var p = $('#p-loop'); if (!drawerOpen() || !p.classList.contains('on')) return;
    if (replyBusy(p)) return;                         // an answer is being typed: do not rebuild under the cursor
    if (loopKind === 'dreams') return renderDreams(p);
    var q = '/api/cdaemon/stream?' + (loopKind === 'reflection' ? 'kind=reflection&' : '') + 'limit=60';
    Promise.all([api('/api/cdaemon'), api(q)]).then(function (r) {
      var st = r[0] || {}, d = r[1] || {}, items = d.items || [], sig = loopKind + ':' + (d.last || 0) + ':' + items.length + ':' + (st.error ? 'e' : 'o') + LANG;
      if (sig === loopSig) return; loopSig = sig; p.textContent = '';
      if (st.error && d.error) { p.appendChild(el('div', 'note', t('loop_unavail') + (d.error || st.error))); return; }
      var head = el('div', 'loophead'), chips = el('div', 'loopchips');
      head.appendChild(loopChips());
      var stat = [], LB = LANG === 'en' ? { frames: 'frames', focus: 'focus', mood: 'mood', pred_err: 'prediction error', llm_calls: 'LLM calls', stale: 'stalled' } : { frames: 'Takte', focus: 'Fokus', mood: 'Stimmung', pred_err: 'Vorhersagefehler', llm_calls: 'LLM-Aufrufe', stale: 'steht' };
      ['frames', 'focus', 'mood', 'pred_err', 'llm_calls'].forEach(function (k) { if (st[k] != null && typeof st[k] !== 'object') stat.push(LB[k] + ' ' + st[k]); });
      if (st.loops) Object.keys(st.loops).forEach(function (k) { var a = Date.now() / 1000 - st.loops[k]; if (a > 900) stat.push(LB.stale + ': ' + k + ' ' + agoS(st.loops[k])); });
      if (stat.length) head.appendChild(el('div', 'loopstat', stat.join(' · ')));
      p.appendChild(head);
      if (!items.length) { p.appendChild(el('div', 'note', t('loop_none'))); return; }
      items.slice().reverse().forEach(function (it) {
        var line = el('div', 'loopline' + (it.kind === 'reflection' ? '' : ' dim')), h = el('div', 'h'), tx = el('div', 'tx' + (loopOpen[it.id] ? '' : ' clip'), String(it.text || ''));
        h.appendChild(el('span', 'kd', String(it.kind || ''))); h.appendChild(el('span', null, agoS(it.ts)));
        var cp = el('button', 'fx mini', t('loop_copy')); cp.type = 'button'; cp.onclick = function () { try { navigator.clipboard.writeText(String(it.text || '')); cp.textContent = t('loop_copied'); } catch (e) { /* kein Zugriff */ } };
        var mo = el('button', 'fx mini', loopOpen[it.id] ? t('loop_less') : t('loop_more')); mo.type = 'button'; mo.onclick = function () { loopOpen[it.id] = !loopOpen[it.id]; loopSig = ''; renderLoop(); };
        h.appendChild(cp); if (String(it.text || '').length > 160) h.appendChild(mo);
        line.appendChild(h); line.appendChild(tx);
        if (it.kind === 'reflection') dreamActions(line, 'refl:' + it.id, MGDreams.quote({ kind: 'refl', ts: it.ts, text: it.text }, LANG));
        p.appendChild(line);
      });
    });
  }
  function loopChips() {
    var chips = el('div', 'loopchips');
    [['reflection', t('loop_refl')], ['dreams', t('loop_dreams')], ['all', t('loop_log')]].forEach(function (c) { var b = el('button', 'fx chip' + (c[0] === loopKind ? ' on' : ''), c[1]); b.type = 'button'; b.onclick = function () { loopKind = c[0]; loopSig = ''; replyOpen = {}; renderLoop(); }; chips.appendChild(b); });
    return chips;
  }
  /* ---------- Träume: Tag (Bernstein) / Nacht (Indigo); eingehen oder als neue Sitzung öffnen ---------- */
  var dreamKind = 'all', replyOpen = {};
  function replyBusy(p) { var a = p.querySelector('.drreply textarea'); return !!(a && (a.value || document.activeElement === a)); }
  function dreamActions(box, key, quote) {
    var row = el('div', 'dract');
    var rb = el('button', 'fx mini', t('dr_respond')); rb.type = 'button'; rb.onclick = function () { replyOpen[key] = !replyOpen[key]; loopSig = ''; renderLoop(); };
    var ob = el('button', 'fx mini', t('dr_open')); ob.type = 'button'; ob.onclick = function () { openQuoteSession(quote, false); };
    row.appendChild(rb); row.appendChild(ob); box.appendChild(row);
    if (!replyOpen[key]) return;
    var f = el('div', 'drreply'), ta = document.createElement('textarea'), sb = el('button', 'btn pri fx', t('send'));
    ta.rows = 2; ta.placeholder = t('dr_ph'); sb.type = 'button';
    function go() { var a = ta.value.trim(); if (!a) { ta.focus(); return; } replyOpen[key] = false; openQuoteSession(quote + '\n\n' + t('dr_lead') + ' ' + a, true); }
    sb.onclick = go; ta.onkeydown = function (e) { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go(); } };
    f.appendChild(ta); f.appendChild(sb); box.appendChild(f); setTimeout(function () { ta.focus(); }, 0);
  }
  function openQuoteSession(text, send) {
    var s = store.create(); curId = s.id; store.setActive(curId); stick = true;
    openView('chat'); renderAll(true, true);
    if (send) { sendText(text, s.id); return; }
    var inp = $('#inp'); inp.value = text + '\n\n'; autosize(); inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length);
  }
  function renderDreams(p) {
    var q = '/api/dream/list?limit=60' + (dreamKind === 'all' ? '' : '&kind=' + dreamKind);
    Promise.all([api('/api/dream'), api(q)]).then(function (r) {
      var st = r[0] || {}, items = (r[1] || {}).items || [], err = st.error || (r[1] || {}).error;
      var sig = 'd:' + dreamKind + ':' + items.map(function (x) { return x.id; }).join(',') + ':' + (st.asleep ? 1 : 0) + ':' + JSON.stringify(replyOpen) + LANG + (err ? 'e' : '');
      if (sig === loopSig || replyBusy(p)) return; loopSig = sig; p.textContent = '';
      var head = el('div', 'loophead'); head.appendChild(loopChips());
      var sub = el('div', 'loopchips drsub');
      [['all', t('dr_all')], ['day', t('dr_day')], ['night', t('dr_night')]].forEach(function (c) { var b = el('button', 'fx chip ' + c[0] + (c[0] === dreamKind ? ' on' : ''), c[1]); b.type = 'button'; b.onclick = function () { dreamKind = c[0]; loopSig = ''; renderLoop(); }; sub.appendChild(b); });
      head.appendChild(sub);
      if (!err) {
        var line = el('div', 'loopstat drstat' + (st.asleep ? ' asleep' : ''), MGDreams.statusLine(st, t));
        if (!st.asleep) { var nb = el('button', 'fx mini', t('dr_now')); nb.type = 'button'; nb.onclick = function () { nb.disabled = true; api('/api/dream/now', { post: true, body: { kind: 'day' } }).then(function (d) { if (d.error) toast(d.error); loopSig = ''; renderLoop(); }); }; line.appendChild(nb); }
        head.appendChild(line);
      }
      p.appendChild(head);
      if (err) { if (err && err.toLowerCase().includes('not found')) {
        p.appendChild(el('div', 'note', t('dr_not_installed')));
      } else {
        p.appendChild(el('div', 'note', t('dr_unavail') + (err || '')));
      } return; }
      if (!items.length) { p.appendChild(el('div', 'note', t('dr_none'))); return; }
      items.forEach(function (it) {
        var night = it.kind === 'night', card = el('div', 'dream ' + (night ? 'night' : 'day')), h = el('div', 'h');
        h.appendChild(el('span', 'kd', (night ? '\u263E ' : '\u2600 ') + t(night ? 'dr_night1' : 'dr_day1')));
        if (it.title) h.appendChild(el('span', 'ttl', String(it.title)));
        if (night && it.cycle) h.appendChild(el('span', null, t('dr_cycle', it.cycle)));
        h.appendChild(el('span', null, agoS(it.ts)));
        var cp = el('button', 'fx mini', t('loop_copy')); cp.type = 'button'; cp.onclick = function () { copyText(String(it.text || ''), cp); }; h.appendChild(cp);
        card.appendChild(h);
        if (it.topic && !night) card.appendChild(el('div', 'topic', String(it.topic)));
        var tx = el('div', 'tx' + (loopOpen['d' + it.id] || !night ? '' : ' clip'), String(it.text || '')); card.appendChild(tx);
        var refl = night && it.phases && Array.isArray(it.phases.reflections) ? it.phases.reflections : [];
        if (night && (refl.length || String(it.text || '').length > 160)) {
          var mo = el('button', 'fx mini more', loopOpen['d' + it.id] ? t('loop_less') : t('loop_more')); mo.type = 'button'; mo.onclick = function () { loopOpen['d' + it.id] = !loopOpen['d' + it.id]; loopSig = ''; renderLoop(); }; card.appendChild(mo);
        }
        if (refl.length && loopOpen['d' + it.id]) { var ul = el('ul', 'drref'); refl.forEach(function (x) { ul.appendChild(el('li', null, String(x))); }); card.appendChild(ul); }
        dreamActions(card, 'dream:' + it.id, MGDreams.quote(it, LANG));
        p.appendChild(card);
      });
    });
  }
  setInterval(function () { if (curTab === 'loop') renderLoop(); }, 4000);
  var classicRoute = false;   // der Rust-Server liefert /classic/ mit Skin; sonst wie bisher
  function consoleUrl() { return location.port === '8861' ? '/' : classicRoute ? '/classic/' : (classicPort && /^\d+$/.test(classicPort) ? 'http://' + location.hostname + ':' + classicPort + '/' : ''); }
  function loadConsole() {
    var p = $('#p-con'), u = consoleUrl(); $('#aClassic').href = u || '#';
    if (p.querySelector('iframe') || p.querySelector('.note')) return;
    if (!u) { p.appendChild(el('div', 'note', t('no_console'))); return; }
    var f = document.createElement('iframe'); f.src = u; f.title = t('tab_con'); p.appendChild(f);
  }
  function renderSettings() {
    var p = $('#p-set'); p.textContent = '';
    function row(label, ctrl) { var r = el('div', 'setrow'); r.appendChild(el('span', null, label)); r.appendChild(ctrl); p.appendChild(r); }
    function seg(opts, cur, fn) { var s = el('div', 'seg'); opts.forEach(function (o) { var b = el('button', 'fx' + (o[0] === cur ? ' on' : ''), o[1]); b.type = 'button'; b.onclick = function () { fn(o[0]); }; s.appendChild(b); }); return s; }
    row(t('set_theme'), seg([['dark', t('dark')], ['dusk', t('dusk')]], curTheme(), function (v) { setTheme(v); }));
    row(t('set_lang'), seg([['de', 'Deutsch'], ['en', 'English']], LANG, setLang));
    var bb = el('button', 'btn fx', t('banner_show')); bb.type = 'button'; bb.onclick = function () { if (banner_.state() === 'collapsed') banner_.toggle(); }; row(t('set_banner'), bb);
    var bs = el('button', 'btn fx', t('nav_chromeset')); bs.type = 'button'; bs.onclick = function () { openView('chromeset'); }; row(t('set_browser'), bs);
    // Gabriel 2026-12-15: no way back to the old console/terminal (Settings link removed, Terminal rail entry removed)
    var rs = el('button', 'btn dng fx', t('clear')); rs.type = 'button'; rs.onclick = clearAll; row(t('set_clear'), rs);
    var sl = el('div', 'slbox'); p.appendChild(sl);
    api('/api/dream/settings').then(function (d) {
      if (d.error) { sl.appendChild(el('div', 'note', t('dr_unavail') + d.error)); return; }
      function save(patch) { api('/api/dream/settings', { post: true, body: MGDreams.payload(patch) }).then(function (r) { toast(r.error ? r.error : t('saved')); if (!r.error) { sl.textContent = ''; renderSettings(); } }); }
      var tm = el('div', 'sltimes');
      [['bedtime', 'set_bed'], ['wake', 'set_wake']].forEach(function (x) {
        var lb = el('label', null, t(x[1])), inp = document.createElement('input'); inp.type = 'time'; inp.value = d[x[0]] || ''; inp.className = 'tin';
        inp.onchange = function () { if (/^\d\d:\d\d$/.test(inp.value)) { var o = {}; o[x[0]] = inp.value; save(o); } };
        lb.appendChild(inp); tm.appendChild(lb);
      });
      var r1 = el('div', 'setrow'); r1.appendChild(el('span', null, t('set_sleep'))); r1.appendChild(seg([['1', t('on')], ['0', t('off')]], d.sleep ? '1' : '0', function (v) { save({ sleep: v === '1' }); })); sl.appendChild(r1);
      var r2 = el('div', 'setrow'); r2.appendChild(el('span', null, '')); r2.appendChild(tm); sl.appendChild(r2);
      var r3 = el('div', 'setrow'); r3.appendChild(el('span', null, t('set_dd'))); r3.appendChild(seg([['1', t('on')], ['0', t('off')]], d.daydreams ? '1' : '0', function (v) { save({ daydreams: v === '1' }); })); sl.appendChild(r3);
    });
  }
  /* ---------- erstes Einrichten: Schlafenszeit einmal fragen (danach unter Einstellungen) ---------- */
  function askSleepOnce() {
    if (sessionStorage.getItem('mgdesk.sleepLater')) return;
    api('/api/dream/settings').then(function (d) {
      if (!d || d.error || d.asked) return;
      var ov = $('#sleepOv'), sh = $('#slcard'); sh.textContent = '';
      var h2 = el('h2', null, t('sl_title')); h2.id = 'slh'; sh.appendChild(h2); sh.appendChild(el('p', 'note', t('sl_body')));
      var tm = el('div', 'sltimes'), ins = {};
      [['bedtime', 'set_bed'], ['wake', 'set_wake']].forEach(function (x) { var lb = el('label', null, t(x[1])), inp = document.createElement('input'); inp.type = 'time'; inp.className = 'tin'; inp.value = d[x[0]] || ''; ins[x[0]] = inp; lb.appendChild(inp); tm.appendChild(lb); });
      sh.appendChild(tm);
      var bar = el('div', 'slbar'), later = el('button', 'btn fx', t('sl_later')), ok = el('button', 'btn pri fx', t('sl_save'));
      later.type = ok.type = 'button';
      function close() { ov.classList.remove('show'); ov.hidden = true; }
      later.onclick = function () { sessionStorage.setItem('mgdesk.sleepLater', '1'); close(); };
      ok.onclick = function () { api('/api/dream/settings', { post: true, body: MGDreams.payload({ bedtime: ins.bedtime.value || d.bedtime, wake: ins.wake.value || d.wake, asked: true }) }).then(function (r) { if (r.error) { toast(r.error); return; } close(); toast(t('saved')); }); };
      bar.appendChild(later); bar.appendChild(ok); sh.appendChild(bar);
      ov.hidden = false; requestAnimationFrame(function () { ov.classList.add('show'); }); ins.bedtime.focus();
    });
  }
  function clearAll() {
    if (!confirm(t('del_all_confirm'))) return;
    Object.keys(runs).forEach(function (id) { stopPoll(id, true); });
    store.clearAll(); curId = store.create().id; store.setActive(curId); renderAll(true, true); toast(t('all_deleted'));
  }
  // same-document view transition (feature-detected, no animation fallback): only when the drawer is already open
  function withVT(fn, allow) {
    if (allow && document.startViewTransition && !reduce) {
      var ran = false, run = function () { if (!ran) { ran = true; fn(); } };
      try { var vt = document.startViewTransition(run); ['ready', 'finished', 'updateCallbackDone'].forEach(function (k) { if (vt && vt[k] && vt[k].catch) vt[k].catch(function () { /* skipped or timed out: harmless */ }); }); setTimeout(run, 300); return; } catch (e) { /* fall through */ } // timer: a page without frames never runs the callback
    }
    fn();
  }
  function openTab(tab, vt) { withVT(function () { openTabNow(tab); }, vt); }
  function openTabNow(tab) {
    curTab = tab;
    document.querySelectorAll('#dtabs button').forEach(function (b) { var on = b.getAttribute('data-t') === tab; b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
    ['act', 'org', 'loop', 'con', 'enc', 'voice', 'set'].forEach(function (x) { $('#p-' + x).classList.toggle('on', x === tab); });
    if (tab === 'act') renderActivity();
    if (tab === 'org') loadOrgans();
    if (tab === 'loop') { loopSig = ''; renderLoop(); }
    if (tab === 'con') loadConsole();
    if (tab === 'enc') renderEnc();
    if (tab === 'set') renderSettings();
  }
  function openDrawer(tab) {
    var was = drawerOpen();
    body.classList.add('rp-open'); var d = $('#drawer'); d.removeAttribute('inert'); d.setAttribute('aria-hidden', 'false'); $('#bRp').classList.add('on');
    openTab(tab || curTab, was);
  }
  function closeDrawer() {
    if (!drawerOpen()) { view = 'chat'; markRail(); return; }
    body.classList.remove('rp-open'); var d = $('#drawer'); d.setAttribute('inert', ''); d.setAttribute('aria-hidden', 'true'); $('#bRp').classList.remove('on');
    view = 'chat'; markRail();
  }
  function toggleDrawer() { if (drawerOpen()) closeDrawer(); else openDrawer(); }
  try { fetch('/classic/', { method: 'HEAD' }).then(function (r) { if (!r.ok) return; classicRoute = true; $('#aClassic').href = '/classic/'; var f = document.querySelector('#p-con iframe'); if (f && f.getAttribute('src') !== '/classic/') f.src = '/classic/'; }).catch(function () { /* kein Skin-Route */ }); } catch (e) { /* ignore */ }
  setInterval(loadOrgans, 10000);
  setInterval(loadAuth, 15000);

  // resizable drawer (pointer drag + arrow keys), width persisted
  var dw = parseInt(lsGet('mgdesk.dw'), 10) || 420;
  function setDw(w) { dw = clamp(Math.round(w), 320, Math.min(1400, Math.round(window.innerWidth * 0.7))); document.documentElement.style.setProperty('--dw', dw + 'px'); }
  (function () {
    var g = $('#dgrip');
    g.addEventListener('pointerdown', function (e) { e.preventDefault(); try { g.setPointerCapture(e.pointerId); } catch (x) { /* synthetic */ } body.classList.add('dragging'); });
    g.addEventListener('pointermove', function (e) { if (body.classList.contains('dragging')) setDw(window.innerWidth - e.clientX); });
    var end = function () { if (body.classList.contains('dragging')) { body.classList.remove('dragging'); lsSet('mgdesk.dw', String(dw)); } };
    g.addEventListener('pointerup', end); g.addEventListener('pointercancel', end);
    g.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') { e.preventDefault(); setDw(dw + 24); lsSet('mgdesk.dw', String(dw)); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); setDw(dw - 24); lsSet('mgdesk.dw', String(dw)); }
    });
  })();

  /* ---------- export ---------- */
  function exportSession() {
    var s = sess(curId); if (!s) return;
    var md = '# ' + s.title + '\n\n' + s.msgs.filter(function (m) { return m.role === 'user' || m.role === 'assistant'; }).map(function (m) { return (m.role === 'user' ? '**> ' : '') + m.text + (m.role === 'user' ? '**' : ''); }).join('\n\n') + '\n';
    var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown' })); a.download = (s.title.replace(/[^\w\-]+/g, '_').slice(0, 40) || 'session') + '.md';
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000); toast(t('exported'));
  }

  /* ---------- name badge, translation card, encounters (GET /api/name, /api/name/peers, /api/name/peer) ---------- */
  var nameData = null, peersData = null, nmLang = null, ncFocus = null, encDetail = false, nmSkip = 0;
  function nmTs(v) {
    if (v == null || v === '') return null;
    var n = typeof v === 'number' ? v : Number(v), d = !isNaN(n) ? new Date(n < 1e12 ? n * 1000 : n) : new Date(v);
    return isNaN(d.getTime()) ? null : d;
  }
  function nmDate(v) { var d = nmTs(v); return d ? d.toLocaleString(LANG === 'en' ? 'en-GB' : 'de-DE', { dateStyle: 'medium', timeStyle: 'short' }) : ''; }
  function nmAgo(v) { var d = nmTs(v); return d ? ago(d.getTime()) : ''; }
  function nmFid(d) { if (d.fid) return String(d.fid); var m = /·\s*(\S+)\s*$/.exec(d.display || ''); return m ? m[1] : ''; }
  function nmMeaning(d, lang) { return String(d[lang === 'en' ? 'meaning_en' : 'meaning_de'] || d.meaning || d.meaning_de || d.meaning_en || ''); }
  // fetch that keeps the HTTP status, so a 404 (route not live yet) can back off quietly
  function getJson(path) {
    return fetch(path, { cache: 'no-store' }).then(function (r) {
      return r.text().then(function (tx) { var j = null; try { j = JSON.parse(tx); } catch (e) { /* not json */ } return { st: r.status, ok: r.ok, d: j }; });
    }).catch(function () { return { st: 0, ok: false, d: null }; });
  }
  function renderName() {
    var b = $('#nbadge');
    if (!nameData || !nameData.name) { b.hidden = true; return; }
    var fid = nmFid(nameData), mean = nmMeaning(nameData, LANG);
    $('#nbName').textContent = String(nameData.name); $('#nbId').textContent = fid; $('#nbMean').textContent = mean;
    b.setAttribute('aria-label', t('nm_badge') + ': ' + nameData.name + (fid ? ' ' + fid : '') + (mean ? '. ' + mean : ''));
    b.classList.toggle('no-mean', !mean); b.hidden = false;
  }
  function loadName() {
    if (document.hidden) return;
    if (nmSkip > 0) { nmSkip--; return; }
    getJson('/api/name').then(function (r) {
      if (r.st === 404 || r.st === 0) { nmSkip = 9; nameData = null; peersData = null; renderName(); setEnc(false); return; } // route not live: stay hidden, retry in ~10 min
      nameData = r.ok && r.d && typeof r.d === 'object' && r.d.name ? r.d : null; renderName();
      if (!nameData && nmOpen()) closeNameCard();
      getJson('/api/name/peers').then(function (p) {
        var l = p.ok && p.d ? (Array.isArray(p.d) ? p.d : (Array.isArray(p.d.peers) ? p.d.peers : null)) : null;
        peersData = l && l.length ? l : null; setEnc(!!peersData);
        if (encOk && curTab === 'enc' && drawerOpen() && !encDetail) renderEnc();
      });
    });
  }
  function setEnc(ok) {
    if (ok === encOk) return;
    encOk = ok; buildTabs();
    if (!ok && curTab === 'enc') { if (drawerOpen()) openTab('act'); else curTab = 'act'; buildTabs(); }
  }
  setInterval(loadName, 60000);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) loadName(); });

  // spotlight: the meaning layer is only visible inside a ~70px circle under the pointer (CSS mask on --mx/--my)
  (function () {
    var b = $('#nbadge'), raf = 0, px = 0, py = 0;
    b.addEventListener('pointermove', function (e) {
      px = e.clientX; py = e.clientY; if (raf) return;
      raf = requestAnimationFrame(function () { raf = 0; var r = b.getBoundingClientRect(); b.style.setProperty('--mx', Math.round(px - r.left) + 'px'); b.style.setProperty('--my', Math.round(py - r.top) + 'px'); });
    });
    b.addEventListener('pointerleave', function () { b.style.removeProperty('--mx'); b.style.removeProperty('--my'); });
    b.addEventListener('click', function () { openNameCard(); });
  })();

  // translation card (dialog, Esc closes, Tab trapped)
  function nmOpen() { return !$('#nameOv').hidden; }
  function openNameCard() {
    var d = nameData; if (!d) return;
    if (nmLang == null) nmLang = LANG;
    var sh = $('#ncard'), fid = nmFid(d); sh.textContent = '';
    sh.setAttribute('aria-label', t('nm_title') + ': ' + d.name);
    sh.appendChild(el('h2', null, String(d.name)));
    var dl = el('dl');
    function row(label, node) { dl.appendChild(el('dt', null, label)); var dd = el('dd'); dd.appendChild(node); dl.appendChild(dd); }
    if (d.origin) row(t('nm_origin'), el('span', null, String(d.origin)));
    var wrap = el('div', 'nc-mean'), mt = el('div', 'nc-mt'), seg = el('div', 'seg'), bt = {};
    function showLang(l) { nmLang = l; mt.textContent = nmMeaning(d, l); Object.keys(bt).forEach(function (k) { bt[k].classList.toggle('on', k === l); bt[k].setAttribute('aria-pressed', k === l ? 'true' : 'false'); }); }
    [['de', 'Deutsch'], ['en', 'English']].forEach(function (x) { var b = el('button', 'fx', x[1]); b.type = 'button'; b.setAttribute('aria-label', t('nm_lang') + ': ' + x[1]); b.onclick = function () { showLang(x[0]); }; bt[x[0]] = b; seg.appendChild(b); });
    wrap.appendChild(seg); wrap.appendChild(mt); row(t('nm_meaning'), wrap); showLang(nmLang);
    if (d.self_view) row(t('nm_self'), el('span', null, String(d.self_view)));
    if (fid) {
      var idw = el('div', 'nc-id'), code = el('code', null, fid), cb = el('button', 'btn fx', t('nm_copy_id')); cb.type = 'button'; cb.onclick = function () { copyText(fid, null); };
      idw.appendChild(code); idw.appendChild(cb); row(t('nm_id'), idw);
    }
    var al = Array.isArray(d.aliases) && d.aliases.length ? d.aliases.slice() : ['Machine God', 'Frankenstein', 'Frank', String(d.name)];
    var seen2 = {}; al = al.map(String).filter(function (x) { var k = x.toLowerCase(); if (seen2[k]) return false; seen2[k] = 1; return true; });
    row(t('nm_alias'), el('span', null, al.join(', ')));
    var since = nmDate(d.chosen_ts); if (since) row(t('nm_since'), el('span', null, since));
    var cl = el('button', 'btn pri fx', t('close')); cl.type = 'button'; cl.onclick = closeNameCard;
    sh.appendChild(dl); sh.appendChild(cl);
    var ov = $('#nameOv'); if (ov.hidden) ncFocus = document.activeElement;
    ov.hidden = false; requestAnimationFrame(function () { ov.classList.add('show'); }); cl.focus();
  }
  function closeNameCard() {
    var ov = $('#nameOv'); if (ov.hidden) return;
    ov.classList.remove('show'); ov.hidden = true;
    if (ncFocus && ncFocus.focus) { try { ncFocus.focus(); } catch (e) { /* gone */ } }
  }
  $('#nameOv').addEventListener('mousedown', function (e) { if (e.target === this) closeNameCard(); });
  $('#nameOv').addEventListener('keydown', function (e) {
    if (e.key !== 'Tab') return;
    var f = $('#ncard').querySelectorAll('button:not([disabled])'); if (!f.length) return;
    var first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    else if (!$('#ncard').contains(document.activeElement)) { e.preventDefault(); first.focus(); }
  });

  // encounters (drawer tab, only when the peers route has entries)
  function shortId(f) { return String(f || '').slice(0, 9); }
  function renderEnc() {
    var p = $('#p-enc'); p.textContent = ''; encDetail = false;
    (peersData || []).forEach(function (x) {
      var c = el('button', 'peer fx'); c.type = 'button';
      var h = el('div', 'ph'); h.appendChild(el('span', 'pn', String(x.name || '?'))); h.appendChild(el('span', 'pid', shortId(x.fid))); c.appendChild(h);
      var la = nmAgo(x.last_seen);
      c.appendChild(el('div', 'pm', (la ? t('enc_last') + ' ' + la + ' · ' : '') + (x.n_messages || 0) + ' ' + t('enc_msgs')));
      if (x.summary) c.appendChild(el('div', 'ps', String(x.summary)));
      c.onclick = function () { openPeer(x); };
      p.appendChild(c);
    });
  }
  function openPeer(x) {
    var p = $('#p-enc'); p.textContent = ''; encDetail = true;
    var back = el('button', 'btn fx', '← ' + t('enc_back')); back.type = 'button'; back.onclick = renderEnc; p.appendChild(back);
    var h = el('div', 'ph big'); h.appendChild(el('span', 'pn', String(x.name || '?'))); h.appendChild(el('span', 'pid', String(x.fid || ''))); p.appendChild(h);
    var meta = []; if (x.first_seen) meta.push(t('enc_first') + ' ' + nmDate(x.first_seen)); if (x.last_seen) meta.push(t('enc_last') + ' ' + nmDate(x.last_seen)); meta.push((x.n_messages || 0) + ' ' + t('enc_msgs'));
    p.appendChild(el('div', 'pm', meta.join(' · '))); if (x.summary) p.appendChild(el('div', 'ps', String(x.summary)));
    var box = el('div', 'evs'); p.appendChild(box);
    getJson('/api/name/peer?fid=' + encodeURIComponent(x.fid || '')).then(function (r) {
      if (!r.ok || !r.d) { box.appendChild(el('div', 'note', t('enc_err') + (r.st || 'offline'))); return; }
      var pr = r.d, ev = Array.isArray(pr.events) ? pr.events : [];
      if (pr.summary && pr.summary !== x.summary) p.insertBefore(el('div', 'ps', String(pr.summary)), box);
      box.appendChild(el('div', 'lbl', t('enc_events')));
      ev.forEach(function (e) {
        var row = el('div', 'ev'), hh = el('div', 'eh'); hh.appendChild(el('span', null, nmDate(e.ts))); if (e.kind) hh.appendChild(el('span', 'ek', String(e.kind)));
        row.appendChild(hh); row.appendChild(el('div', 'et', String(e.text == null ? '' : e.text))); box.appendChild(row);
      });
    });
  }

  /* ---------- palette (Ctrl/Cmd+K) ---------- */
  function actions() {
    var out = [
      { id: 'a:new', label: t('a_new'), kbd: 'Ctrl N', kw: 'new session neu chat', run: newSession },
      { id: 'a:theme', label: t('a_theme'), kw: 'theme dark dusk dunkel dämmerung design', run: toggleTheme },
      { id: 'a:drawer', label: t('a_drawer'), kbd: 'Ctrl J', kw: 'drawer panel seitenfenster', run: toggleDrawer },
      { id: 'a:focus', label: t('a_focus'), kbd: '/', kw: 'composer eingabe focus', run: function () { $('#inp').focus(); } },
      { id: 'a:pin', label: t('a_pin'), kbd: 'Ctrl B', kw: 'sidebar rail leiste pin', run: function () { body.classList.toggle('rail-pin'); } },
      { id: 'a:banner', label: t('a_banner'), kw: 'banner header kopf', run: function () { banner_.toggle(); } },
      { id: 'a:export', label: t('a_export'), kw: 'export download markdown speichern', run: exportSession },
      { id: 'a:lang', label: t('a_lang'), kw: 'language sprache english deutsch', run: function () { setLang(LANG === 'de' ? 'en' : 'de'); } },
      { id: 'a:keys', label: t('a_keys'), kbd: '?', kw: 'shortcuts tastenkürzel hilfe help', run: openSheet },
      { id: 'a:delete', label: t('a_delete'), kw: 'delete remove löschen', run: function () { removeSession(curId); } }
    ];
    if (nameData) out.push({ id: 'a:name', label: t('a_name'), kw: 'name identity id entität identität badge namen', run: openNameCard });
    if (encOk) out.push({ id: 'a:enc', label: t('a_enc'), kw: 'encounters begegnungen peers other frankenstein', run: function () { openDrawer('enc'); } });
    if (isRunning(curId)) out.unshift({ id: 'a:stop', label: t('a_stop'), kbd: 'Esc', kw: 'stop cancel abbrechen', boost: 40, run: stopRun });
    return out.map(function (x) { return { id: x.id, label: x.label, kbd: x.kbd, keywords: x.kw, boost: x.boost, tag: t('g_act'), run: x.run }; });
  }
  function paletteItems(q) {
    var out = [], ql = String(q || '').trim().toLowerCase();
    var list = ql ? store.search(ql) : store.list().slice(0, 8);
    list.slice(0, 30).forEach(function (s) {
      var contentOnly = ql && s.title.toLowerCase().indexOf(ql) < 0;
      out.push({ id: 's:' + s.id, label: s.title, hint: ago(s.updated) + (isRunning(s.id) ? ' · ' + t('work') : ''), tag: t('g_sess'), keywords: contentOnly ? ql : '', boost: contentOnly ? -600 : 0, run: function () { select(s.id); } });
    });
    VIEWS.forEach(function (v, i) { out.push({ id: 'v:' + v.id, label: t(v.k), tag: t('g_view'), kbd: 'Alt ' + (i + 1), keywords: v.kw, run: function () { openView(v.id); } }); });
    return out.concat(actions());
  }
  var pal = P.mount({ getItems: paletteItems, t: t, icon: function (n) { return icon(n, 24); } });

  /* ---------- shortcut sheet ---------- */
  var sheetFocus = null;
  function sheetOpen() { return !$('#sheetOv').hidden; }
  function openSheet() {
    var sh = $('#sheet'); sh.textContent = ''; sh.appendChild(el('h2', null, t('sheet_title')));
    var dl = el('dl');
    [['Ctrl K', 'k_palette'], ['/', 'k_focus'], ['Enter / Ctrl Enter', 'k_send'], ['Shift Enter', 'k_nl'], ['Ctrl N', 'k_new'], ['Alt 1 – 7', 'k_rail'], ['Ctrl B', 'k_pin'], ['Ctrl J', 'k_drawer'], ['Esc', 'k_stop'], ['?', 'k_keys']].forEach(function (r) {
      var dt = el('dt'); r[0].split(' ').forEach(function (k) { if (k === '/' && r[0].indexOf('Enter') > 0) dt.appendChild(document.createTextNode('/')); else dt.appendChild(el('kbd', null, k)); });
      dl.appendChild(dt); dl.appendChild(el('dd', null, t(r[1])));
    });
    sh.appendChild(dl);
    var cb = el('button', 'btn pri fx', t('close')); cb.type = 'button'; cb.onclick = closeSheet; sh.appendChild(cb);
    sheetFocus = document.activeElement; var ov = $('#sheetOv'); ov.hidden = false; requestAnimationFrame(function () { ov.classList.add('show'); }); cb.focus();
  }
  function closeSheet() { var ov = $('#sheetOv'); ov.classList.remove('show'); ov.hidden = true; if (sheetFocus && sheetFocus.focus) { try { sheetFocus.focus(); } catch (e) { /* gone */ } } }
  $('#sheetOv').addEventListener('mousedown', function (e) { if (e.target === this) closeSheet(); });

  /* ---------- magnetic hover, ripple ---------- */
  var reduce = !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  var fine = !!(window.matchMedia && matchMedia('(hover: hover) and (pointer: fine)').matches);
  var magEl = null, magRaf = 0;
  function resetMag(m) { m.style.setProperty('--mx', '0px'); m.style.setProperty('--my', '0px'); m.__tx = 0; m.__ty = 0; }
  document.addEventListener('pointermove', function (e) {
    if (reduce || !fine) return;
    var m = e.target.closest ? e.target.closest('.mag') : null;
    if (magEl && magEl !== m) resetMag(magEl);
    magEl = m; if (!m || magRaf) return;
    var x = e.clientX, y = e.clientY;
    magRaf = requestAnimationFrame(function () {
      magRaf = 0; if (!magEl) return;
      var r = magEl.getBoundingClientRect(), tx = magEl.__tx || 0, ty = magEl.__ty || 0;
      var cx = r.left + r.width / 2 - tx, cy = r.top + r.height / 2 - ty;
      magEl.__tx = clamp((x - cx) * 0.2, -6, 6); magEl.__ty = clamp((y - cy) * 0.2, -6, 6);
      magEl.style.setProperty('--mx', magEl.__tx.toFixed(1) + 'px'); magEl.style.setProperty('--my', magEl.__ty.toFixed(1) + 'px');
    });
  });
  document.addEventListener('pointerout', function (e) { if (magEl && !(e.relatedTarget && magEl.contains(e.relatedTarget))) { resetMag(magEl); magEl = null; } });
  document.addEventListener('pointerdown', function (e) {
    var b = e.target.closest ? e.target.closest('.fx') : null;
    if (!b || reduce || b.disabled || b.getAttribute('aria-disabled') === 'true') return;
    var r = b.getBoundingClientRect(), d = Math.max(r.width, r.height) * 2, s = el('span', 'rip');
    s.style.cssText = 'width:' + d + 'px;height:' + d + 'px;left:' + (e.clientX - r.left - d / 2) + 'px;top:' + (e.clientY - r.top - d / 2) + 'px';
    b.appendChild(s); setTimeout(function () { if (s.parentNode) s.remove(); }, 700);
  });
  // cursor light on glass surfaces: two custom properties, rAF-throttled, no permanent loop
  var lightEl = null, lightRaf = 0;
  document.addEventListener('pointermove', function (e) {
    if (reduce || !fine) return;
    var g = e.target.closest ? e.target.closest('.glass') : null;
    if (lightEl && lightEl !== g) { lightEl.style.removeProperty('--cx'); lightEl.style.removeProperty('--cy'); }
    lightEl = g; if (!g || lightRaf) return;
    var x = e.clientX, y = e.clientY;
    lightRaf = requestAnimationFrame(function () {
      lightRaf = 0; if (!lightEl) return;
      var r = lightEl.getBoundingClientRect();
      lightEl.style.setProperty('--cx', Math.round(x - r.left) + 'px'); lightEl.style.setProperty('--cy', Math.round(y - r.top) + 'px');
    });
  });
  document.addEventListener('visibilitychange', function () { body.classList.toggle('paused', document.hidden); });

  /* ---------- wiring ---------- */
  $('#bNew').onclick = newSession;
  $('#bPin').onclick = function () { body.classList.toggle('rail-pin'); };
  $('#bRail').onclick = function () { body.classList.toggle('rail-open'); };
  $('#scrimM').onclick = function () { body.classList.remove('rail-open'); };
  $('#bRp').onclick = toggleDrawer;
  $('#bDclose').onclick = closeDrawer;
  $('#bPal').onclick = function () { pal.open(); };
  $('#bTheme').onclick = toggleTheme;
  $('#emblem').onclick = function () { banner_.toggle(); };
  var att = window.MGAttach ? window.MGAttach.mount({ inp: $('#inp'), btn: $('#bAttach'), cmpw: $('#cmpw'), before: $('#pill'), toast: toast, onChange: autosize }) : null;  // Strg+V / Drag&Drop / Knopf -> /api/upload
  var voiceBar = null;   // Live-Sprachmodus: Reiter "Stimme" im rechten Seitenfenster, Knopf neben dem Status schaltet ihn ein/aus
  if (window.MGSprache) {
    $('#bVoice').appendChild(icon('mic', 20));
    window.MGSprache.mount({ btn: $('#bVoice'), toast: toast, msg: function (k) { return SM[LANG][k]; } });
    if (window.MGAvatar) window.MGAvatar.mount({ btn: $('#bVoice') });  // Avatar erscheint/verschwindet mit dem Sprachmodus
  }
  if (window.MGShot) window.MGShot.mount({ att: att, toast: toast, inp: $('#inp') });  // Strg+Z tippen = Bildschirm, halten = Bereich frei waehlen
  $('#bSend').onclick = onSend;
  $('#q').oninput = renderList;
  $('#ttl').onclick = function () {
    var s = sess(curId); if (!s) return;
    var i = el('input', 'ttl-in'); i.value = s.title; i.maxLength = 80; i.setAttribute('aria-label', t('rename_prompt'));
    var tt = $('#ttl'); tt.replaceWith(i); i.focus(); i.select();
    var done = function (save) { if (save) store.rename(curId, i.value); i.replaceWith(tt); refresh(); };
    i.onkeydown = function (e) { if (e.key === 'Enter') done(true); else if (e.key === 'Escape') { e.stopPropagation(); done(false); } };
    i.onblur = function () { if (i.isConnected) done(true); };
  };
  $('#ttl').onkeydown = function (e) { if (e.key === 'Enter') this.click(); };
  col.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('button[data-copy]'); if (!b) return;
    var code = b.closest('.code'), c = code && code.querySelector('code');
    if (c) copyText(c.textContent, b);
  });
  var inp = $('#inp');
  inp.addEventListener('input', autosize);
  inp.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); onSend(); }
    else if (e.key === 'ArrowUp' && !inp.value && lastSent) { e.preventDefault(); inp.value = lastSent; autosize(); }
  });
  document.addEventListener('keydown', function (e) {
    var tg = e.target, typing = !!(tg && (tg.tagName === 'INPUT' || tg.tagName === 'TEXTAREA' || tg.tagName === 'SELECT' || tg.isContentEditable));
    var a = P.matchShortcut(e, typing); if (!a) return;
    if (a === 'escape') {
      if (pal.isOpen()) { pal.close(); e.preventDefault(); }
      else if (sheetOpen()) { closeSheet(); e.preventDefault(); }
      else if (nmOpen()) { closeNameCard(); e.preventDefault(); }
      else if (body.classList.contains('rail-open')) { body.classList.remove('rail-open'); e.preventDefault(); }
      else if (drawerOpen()) { closeDrawer(); e.preventDefault(); }
      else if (isRunning(curId)) { stopRun(); e.preventDefault(); }
      return;
    }
    if (a === 'palette') { e.preventDefault(); if (sheetOpen()) closeSheet(); if (nmOpen()) closeNameCard(); if (pal.isOpen()) pal.close(); else pal.open(); return; }
    if (pal.isOpen() || sheetOpen() || nmOpen()) return;
    e.preventDefault();
    if (a === 'send') { if (tg !== inp) onSend(); }
    else if (a === 'new') newSession();
    else if (a === 'rail-pin') body.classList.toggle('rail-pin');
    else if (a === 'drawer') toggleDrawer();
    else if (a === 'focus-composer') inp.focus();
    else if (a === 'sheet') openSheet();
    else if (a.indexOf('rail:') === 0) { var vv = VIEWS[parseInt(a.slice(5), 10) - 1]; if (vv) openView(vv.id); }
  });
  if (window.ResizeObserver) { new ResizeObserver(function () { document.documentElement.style.setProperty('--cmph', Math.round($('#cmpw').getBoundingClientRect().height) + 'px'); }).observe($('#cmpw')); }

  /* ---------- intro hooks: UI must be fully visible even if intro.js is missing or fails ---------- */
  var uiStarted = false, safety = null, flyAnims = [];
  var SPRING_LIN = 'linear(0,.159,.465,.752,.95,1.052,1.083,1.074,1.049,1.024,1.006,.997,.993,.994,.996,.998,.999,1,1.001,1.001,1)';
  function springEasing() {
    try { if (window.CSS && CSS.supports && CSS.supports('transition-timing-function', 'linear(0,1)')) return SPRING_LIN; } catch (e) { /* old engine */ }
    return 'cubic-bezier(.2,.9,.25,1.15)';
  }
  function startUi() { if (!uiStarted) { uiStarted = true; bannerFirst = true; banner_.start(); bannerFirst = false; } }
  function introDone() {
    clearTimeout(safety); body.classList.remove('intro-pre', 'intro-throw'); body.classList.add('intro-done');
    flyAnims.forEach(function (a) { try { a.cancel(); } catch (e) { /* gone */ } }); flyAnims = []; body.classList.remove('waapi');
    startUi();
  }
  // panels thrown from the burst centre to their slots (FLIP, WAAPI, spring linear(), stagger 70 ms); the CSS keyframes stay as fallback
  function throwPanels() {
    var nodes = document.querySelectorAll('[data-fly]');
    if (reduce || !nodes.length || !Element.prototype.animate) return;
    var rs = getComputedStyle(document.documentElement), cx = parseFloat(rs.getPropertyValue('--mg-burst-x')), cy = parseFloat(rs.getPropertyValue('--mg-burst-y'));
    if (isNaN(cx) || isNaN(cy)) { cx = window.innerWidth / 2; cy = window.innerHeight * 0.44; }
    body.classList.add('waapi'); // switches the CSS fallback animation off
    var ease = springEasing();
    nodes.forEach(function (n, k) {
      var r = n.getBoundingClientRect(), idx = parseInt(n.style.getPropertyValue('--i'), 10); if (isNaN(idx)) idx = k;
      var dx = Math.round(cx - (r.left + r.width / 2)), dy = Math.round(cy - (r.top + r.height / 2)), rot = (idx % 2 ? 1 : -1) * (7 + idx * 2);
      try {
        flyAnims.push(n.animate([
          { transform: 'translate(' + dx + 'px,' + dy + 'px) rotate(' + rot + 'deg) scale(.18)', opacity: 0 },
          { opacity: 1, offset: 0.3 },
          { transform: 'none', opacity: 1 }
        ], { duration: 700, delay: idx * 70, easing: ease, fill: 'both' }));
      } catch (e) { body.classList.remove('waapi'); }
    });
  }
  // start offsets for the CSS fallback keyframes (used when WAAPI is unavailable)
  function prepIntro() {
    var cx = window.innerWidth / 2, cy = window.innerHeight * 0.44, rots = [-9, 7, -6, 10];
    document.querySelectorAll('[data-fly]').forEach(function (n, i) {
      var r = n.getBoundingClientRect();
      n.style.setProperty('--fx', Math.round(cx - (r.left + r.width / 2)) + 'px'); n.style.setProperty('--fy', Math.round(cy - (r.top + r.height / 2)) + 'px'); n.style.setProperty('--fr', rots[i % rots.length] + 'deg');
    });
  }
  function startIntro() {
    if (window.MGIntro && typeof window.MGIntro.play === 'function') {
      if (window.matchMedia && matchMedia('(max-width:900px)').matches) { var rl = $('#rail'); if (rl) rl.removeAttribute('data-fly'); } // off-canvas rail on small screens
      body.classList.add('intro-pre'); prepIntro();
      safety = setTimeout(function () { try { window.MGIntro.skip(); } catch (e) { /* no skip */ } introDone(); }, 12000);
      try { window.MGIntro.play({ assetBase: '/ui-assets/', onDone: introDone, onPhase: function (n) { if (n === 'throw') throwPanels(); } }); } catch (e) { introDone(); }
    } else introDone();
  }

  /* ---------- boot ---------- */
  applyI18n();
  $('#bPal').appendChild(icon('search', 20)); $('#bTheme').appendChild(icon('theme', 20)); $('#bRp').appendChild(icon('drawer', 20)); $('#bRail').appendChild(icon('menu', 20));
  $('#bDclose').appendChild(icon('close', 16, true)); $('#bAttach').appendChild(icon('attach', 20, true)); $('#icNew').appendChild(icon('plus', 18, true)); $('#icPin').appendChild(icon('pin', 24, true));
  document.querySelector('#bSend .s-arrow').appendChild(icon('send', 22, true));
  buildRail(); buildTabs();
  var a0 = activeId(); curId = a0 && sess(a0) ? a0 : (store.list()[0] || store.create()).id; store.setActive(curId);
  renderAll(true, true); autosize(); loadModels(); loadAuth(); loadName();
  // resume runs that were still going when the page was closed
  store.list().forEach(function (s) {
    if (!s.job) return;
    api('/api/chat/poll?job=' + encodeURIComponent(s.job) + '&after=0').then(function (d) {
      if (d.error || !d.state) { store.setJob(s.id, null); return; }
      if (/^(running|queued)$/.test(d.state)) {
        // events already stored are replayed from 0 only if the stored transcript lacks them: keep it simple and continue from now
        startPoll(s.id, s.job, typeof d.next === 'number' ? d.next : 0);
      } else store.setJob(s.id, null);
    });
  });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', startIntro); else startIntro();
  setTimeout(askSleepOnce, 11000);   // after the intro (<= 10 s)
  if (window.requestIdleCallback) requestIdleCallback(probeAssets); else setTimeout(probeAssets, 1200);
  window.addEventListener('beforeunload', function () { /* runs live on the server; nothing to flush */ });
})();
