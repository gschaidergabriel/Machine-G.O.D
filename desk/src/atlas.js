/* Atlas page native in the Desk: people profiles + world model + chronicle in one place, with a free-text search and filters
   (gender, country, language, place, channel, age, guest, interests, labels, data points). Data comes from the read-only host bridge
   sync/mgd_atlas.py (port 8881); nothing on this page changes any data.
   Vanilla ES5, textContent only. window.MGAtlas = { mount, query, toggle, barPct, langName, landName, genderText, STR, ... }. */
(function (root) {
  'use strict';
  var STR = {
    de: {
      title: 'Atlas', sub: 'Alle Menschen, das Weltmodell und die Chronik an einem Ort. Suche in normaler Sprache oder klicke Filter an. Diese Seite liest nur, sie ändert nichts.',
      ph: ['Frauen aus Deutschland, die Englisch sprechen', 'Gäste mit Wohnmobil 2025', 'Frauen aus Graz', 'englischsprachige Gäste', 'Gäste aus den Niederlanden', 'Geburtstag im Jänner'],
      go: 'Suchen', clear: 'Alles zurücksetzen', t_people: 'Menschen', t_world: 'Welt', t_over: 'Überblick', loading: 'lädt …',
      down: 'Die Atlas-Brücke ist nicht erreichbar. Läuft sie? („mgd up“)', building: 'Der Atlas baut gerade sein Verzeichnis auf, bitte ein paar Sekunden warten …',
      only_sure: 'Nur Belegtes', only_sure_d: 'Vermutungen weglassen (Geschlecht aus dem Vornamen, Sprache aus dem Land, Land aus der Vorwahl)',
      understood: 'Verstanden:', ext: 'Kontaktsuche', hits: '{n} Menschen', hits1: '1 Mensch', none: 'Niemand passt zu dieser Suche. Nimm einen Filter weg.',
      capped: 'Die Kontaktsuche hat sehr viele Treffer, es werden nur die ersten {n} berücksichtigt.', own_search: 'Die Kontaktsuche (Port 8641) antwortet nicht, darum wurde einfach im Text gesucht.',
      sort: 'Reihenfolge', s_relevanz: 'Passend zuerst', s_punkte: 'Meiste Daten zuerst', s_name: 'Name A–Z', s_letzte: 'Letzter Kontakt zuerst',
      min_pts: 'Mindestens {n} Datenpunkte', more: 'Mehr zeigen', filters: 'Filter', show_more: '+ mehr', show_less: '− weniger',
      f_geschlecht: 'Geschlecht', f_land: 'Land', f_sprache: 'Sprache', f_alter: 'Alter', f_gast: 'Gast', f_gastjahr: 'Gast im Jahr', f_kanal: 'Kanal', f_ort: 'Ort',
      f_interesse: 'Interesse', f_label: 'Label', f_hat: 'Hat', f_stufe: 'Datendichte',
      g_w: 'weiblich', g_m: 'männlich', g_u: 'unbekannt', g_guess: 'vermutet (Vorname)', g_stated: 'angegeben',
      q_angegeben: 'angegeben', q_nachrichten: 'aus Nachrichten', q_land: 'vermutet (Land)',
      lq_Adresse: 'Adresse', lq_Telefonvorwahl: 'Telefonvorwahl', lq_Staatsangehoerigkeit: 'Staatsangehörigkeit', lq_Geburtsort: 'Geburtsort', lq_angegeben: 'angegeben',
      ja: 'ja', nein: 'nein', guest: 'Gast', age: '{n} Jahre', bday: 'Geburtstag bald', pts: '{n} Datenpunkte', last: 'zuletzt {d}', inter: '{n} Nachrichten',
      st_leer: 'leer', st_duenn: 'dünn', st_mittel: 'mittel', st_gut: 'gut', st_reich: 'reich', ag_unbekannt: 'Alter unbekannt', ag_u18: 'unter 18',
      h_telefon: 'Telefon', h_email: 'E-Mail', h_adresse: 'Adresse', h_geburtstag: 'Geburtstag', h_firma: 'Firma/Beruf', h_fahrzeug: 'Fahrzeug', h_notiz: 'Notiz',
      h_zusammenfassung: 'Zusammenfassung', h_verlauf: 'Nachrichten', h_aufenthalt: 'Aufenthalt', h_url: 'Link', h_beziehung: 'Beziehung', h_kalender: 'Kalender',
      h_geburtstag_bald: 'Geburtstag bald', h_gast: 'Gast', h_label: 'Label', h_interesse: 'Interesse', h_land: 'Land', h_ort: 'Ort', h_sprache: 'Sprache',
      d_close: 'Schließen', d_open: 'Im Kontaktprofil öffnen', d_card: 'Steckbrief', d_fields: 'Alle Angaben', d_places: 'Orte', d_channels: 'Kanäle',
      d_interests: 'Interessen', d_labels: 'Labels', d_summ: 'Zusammenfassungen', d_inter: 'Nachrichten und Kontakte', d_lastn: 'Letzte Kontakte (ohne Inhalt)',
      d_gender: 'Geschlecht', d_lang: 'Sprachen', d_land: 'Herkunft (Land)', d_age: 'Alter', d_pts: 'Datenpunkte', d_notes: 'Notizen', d_texts: 'Nachrichtenauszüge',
      d_source: 'Quelle', d_sure: 'Sicherheit', d_derived: 'abgeleitet', d_safe: 'gesichert', d_cand: 'nur vermutet', d_none: '–', d_unknown: 'unbekannt',
      d_hint: 'Telefonnummern und E-Mails stehen nur hier in der Einzelansicht, nie in der Liste.',
      k_phone: 'Telefon', k_email: 'E-Mail', k_stay: 'Aufenthalt', k_url: 'Link', k_fact: 'Fakt', k_birthday: 'Geburtstag', k_org: 'Firma', k_vehicle: 'Fahrzeug',
      k_nickname: 'Spitzname', k_title: 'Beruf/Titel', k_relation: 'Beziehung', k_language: 'Sprache', k_event: 'Jahrestag', k_nationality: 'Staatsangehörigkeit', k_custom: 'Eigenes Feld',
      w_ph: 'Im Weltmodell suchen, zum Beispiel „SeiMensch“ oder „Willhaben“', w_ent: 'Dinge im Weltmodell', w_graph: 'Verbindungen', w_art: 'Bausteine (Chronik)',
      w_lern: 'Gelerntes (Chronik)', w_komm: 'Nachrichten-Schritte mit diesem Wort', w_people: 'Menschen mit diesem Namen', w_none: 'Nichts gefunden.', w_all: 'alle',
      w_children: '{n} darunter', w_refs: '{n} Erwähnungen', w_parent: 'gehört zu {p}', w_recent: 'Zuletzt gelernt',
      o_people: 'Menschen', o_points: 'Datenpunkte', o_guests: 'Gäste', o_birth: 'mit Geburtsjahr', o_lang_msg: 'Sprache aus Nachrichten erkannt',
      o_gender: 'Geschlecht', o_gender_d: 'Nur bei {a} Menschen steht es ausdrücklich da (Anrede, Titel). Der Rest ist aus dem Vornamen vermutet.',
      o_lands: 'Länder', o_lands_d: 'Hell = belegt (Adresse, Staatsangehörigkeit), dunkel = nur aus der Telefonvorwahl.', o_nolands: '{n} ohne Land',
      o_langs: 'Sprachen', o_langs_d: 'Grün = angegeben oder aus Nachrichten, grau = nur aus dem Land vermutet.', o_density: 'Datendichte', o_ages: 'Alter',
      o_channels: 'Kanäle', o_world: 'Weltmodell und Chronik', o_names: 'Vornamen-Liste: {n} Namen', o_stand: 'Stand {s}',
      o_ent: 'Dinge', o_nodes: 'Graph-Knoten', o_edges: 'Graph-Kanten', o_refs: 'Erwähnungen', o_arte: 'Bausteine', o_lern: 'Gelerntes', o_komm: 'Nachrichten-Schritte',
      o_click: 'Klick auf einen Balken zeigt diese Menschen.'
    },
    en: {
      title: 'Atlas', sub: 'All people, the world model and the chronicle in one place. Search in plain language or click filters. This page only reads, it changes nothing.',
      ph: ['women from Germany who speak English', 'guests with a camper 2025', 'women from Graz', 'English-speaking guests', 'guests from the Netherlands', 'birthday in January'],
      go: 'Search', clear: 'Reset everything', t_people: 'People', t_world: 'World', t_over: 'Overview', loading: 'loading …',
      down: 'The Atlas bridge is not reachable. Is it running? ("mgd up")', building: 'The Atlas is building its index, please wait a few seconds …',
      only_sure: 'Only evidence', only_sure_d: 'Leave out guesses (gender from the first name, language from the country, country from the phone prefix)',
      understood: 'Understood:', ext: 'contact search', hits: '{n} people', hits1: '1 person', none: 'Nobody matches this search. Remove a filter.',
      capped: 'The contact search has very many hits, only the first {n} are used.', own_search: 'The contact search (port 8641) does not answer, so a simple text search was used.',
      sort: 'Order', s_relevanz: 'Best match first', s_punkte: 'Most data first', s_name: 'Name A–Z', s_letzte: 'Latest contact first',
      min_pts: 'At least {n} data points', more: 'Show more', filters: 'Filters', show_more: '+ more', show_less: '− less',
      f_geschlecht: 'Gender', f_land: 'Country', f_sprache: 'Language', f_alter: 'Age', f_gast: 'Guest', f_gastjahr: 'Guest in year', f_kanal: 'Channel', f_ort: 'Place',
      f_interesse: 'Interest', f_label: 'Label', f_hat: 'Has', f_stufe: 'Data density',
      g_w: 'female', g_m: 'male', g_u: 'unknown', g_guess: 'guessed (first name)', g_stated: 'stated',
      q_angegeben: 'stated', q_nachrichten: 'from messages', q_land: 'guessed (country)',
      lq_Adresse: 'address', lq_Telefonvorwahl: 'phone prefix', lq_Staatsangehoerigkeit: 'citizenship', lq_Geburtsort: 'place of birth', lq_angegeben: 'stated',
      ja: 'yes', nein: 'no', guest: 'Guest', age: '{n} years', bday: 'birthday soon', pts: '{n} data points', last: 'last {d}', inter: '{n} messages',
      st_leer: 'empty', st_duenn: 'thin', st_mittel: 'medium', st_gut: 'good', st_reich: 'rich', ag_unbekannt: 'age unknown', ag_u18: 'under 18',
      h_telefon: 'Phone', h_email: 'E-mail', h_adresse: 'Address', h_geburtstag: 'Birthday', h_firma: 'Company/job', h_fahrzeug: 'Vehicle', h_notiz: 'Note',
      h_zusammenfassung: 'Summary', h_verlauf: 'Messages', h_aufenthalt: 'Stay', h_url: 'Link', h_beziehung: 'Relation', h_kalender: 'Calendar',
      h_geburtstag_bald: 'Birthday soon', h_gast: 'Guest', h_label: 'Label', h_interesse: 'Interest', h_land: 'Country', h_ort: 'Place', h_sprache: 'Language',
      d_close: 'Close', d_open: 'Open the contact profile', d_card: 'Profile', d_fields: 'All details', d_places: 'Places', d_channels: 'Channels',
      d_interests: 'Interests', d_labels: 'Labels', d_summ: 'Summaries', d_inter: 'Messages and contacts', d_lastn: 'Latest contacts (without content)',
      d_gender: 'Gender', d_lang: 'Languages', d_land: 'Origin (country)', d_age: 'Age', d_pts: 'Data points', d_notes: 'Notes', d_texts: 'Message excerpts',
      d_source: 'Source', d_sure: 'Certainty', d_derived: 'derived', d_safe: 'confirmed', d_cand: 'only guessed', d_none: '–', d_unknown: 'unknown',
      d_hint: 'Phone numbers and e-mails are shown only here in the single view, never in the list.',
      k_phone: 'Phone', k_email: 'E-mail', k_stay: 'Stay', k_url: 'Link', k_fact: 'Fact', k_birthday: 'Birthday', k_org: 'Company', k_vehicle: 'Vehicle',
      k_nickname: 'Nickname', k_title: 'Job/title', k_relation: 'Relation', k_language: 'Language', k_event: 'Anniversary', k_nationality: 'Citizenship', k_custom: 'Own field',
      w_ph: 'Search the world model, for example "SeiMensch" or "Willhaben"', w_ent: 'Things in the world model', w_graph: 'Connections', w_art: 'Building blocks (chronicle)',
      w_lern: 'Learned (chronicle)', w_komm: 'Message steps with this word', w_people: 'People with this name', w_none: 'Nothing found.', w_all: 'all',
      w_children: '{n} below', w_refs: '{n} mentions', w_parent: 'belongs to {p}', w_recent: 'Learned lately',
      o_people: 'People', o_points: 'Data points', o_guests: 'Guests', o_birth: 'with year of birth', o_lang_msg: 'Language detected from messages',
      o_gender: 'Gender', o_gender_d: 'Only for {a} people it is stated (salutation, title). The rest is guessed from the first name.',
      o_lands: 'Countries', o_lands_d: 'Light = evidence (address, citizenship), dark = only from the phone prefix.', o_nolands: '{n} without a country',
      o_langs: 'Languages', o_langs_d: 'Green = stated or from messages, grey = only guessed from the country.', o_density: 'Data density', o_ages: 'Age',
      o_channels: 'Channels', o_world: 'World model and chronicle', o_names: 'First-name list: {n} names', o_stand: 'As of {s}',
      o_ent: 'Things', o_nodes: 'Graph nodes', o_edges: 'Graph edges', o_refs: 'Mentions', o_arte: 'Building blocks', o_lern: 'Learned', o_komm: 'Message steps',
      o_click: 'Click a bar to see these people.'
    }
  };
  var LANGS = { de: ['Deutsch', 'German'], en: ['Englisch', 'English'], fr: ['Französisch', 'French'], it: ['Italienisch', 'Italian'], es: ['Spanisch', 'Spanish'],
    pt: ['Portugiesisch', 'Portuguese'], nl: ['Niederländisch', 'Dutch'], pl: ['Polnisch', 'Polish'], cs: ['Tschechisch', 'Czech'], sk: ['Slowakisch', 'Slovak'],
    hu: ['Ungarisch', 'Hungarian'], sl: ['Slowenisch', 'Slovenian'], hr: ['Kroatisch', 'Croatian'], sr: ['Serbisch', 'Serbian'], ro: ['Rumänisch', 'Romanian'],
    bg: ['Bulgarisch', 'Bulgarian'], ru: ['Russisch', 'Russian'], uk: ['Ukrainisch', 'Ukrainian'], tr: ['Türkisch', 'Turkish'], el: ['Griechisch', 'Greek'],
    da: ['Dänisch', 'Danish'], sv: ['Schwedisch', 'Swedish'], no: ['Norwegisch', 'Norwegian'], fi: ['Finnisch', 'Finnish'], ja: ['Japanisch', 'Japanese'],
    zh: ['Chinesisch', 'Chinese'], ar: ['Arabisch', 'Arabic'] };
  var LANDS = { AT: ['Österreich', 'Austria'], DE: ['Deutschland', 'Germany'], CH: ['Schweiz', 'Switzerland'], IT: ['Italien', 'Italy'], FR: ['Frankreich', 'France'],
    NL: ['Niederlande', 'Netherlands'], BE: ['Belgien', 'Belgium'], CZ: ['Tschechien', 'Czechia'], SK: ['Slowakei', 'Slovakia'], HU: ['Ungarn', 'Hungary'],
    SI: ['Slowenien', 'Slovenia'], HR: ['Kroatien', 'Croatia'], PL: ['Polen', 'Poland'], GB: ['Großbritannien', 'United Kingdom'], US: ['USA', 'USA'],
    ES: ['Spanien', 'Spain'], PT: ['Portugal', 'Portugal'], JP: ['Japan', 'Japan'], RO: ['Rumänien', 'Romania'], BG: ['Bulgarien', 'Bulgaria'],
    RU: ['Russland', 'Russia'], UA: ['Ukraine', 'Ukraine'], TR: ['Türkei', 'Turkey'], GR: ['Griechenland', 'Greece'], DK: ['Dänemark', 'Denmark'],
    SE: ['Schweden', 'Sweden'], NO: ['Norwegen', 'Norway'], FI: ['Finnland', 'Finland'], LU: ['Luxemburg', 'Luxembourg'], LI: ['Liechtenstein', 'Liechtenstein'],
    IE: ['Irland', 'Ireland'], CN: ['China', 'China'], EG: ['Ägypten', 'Egypt'], ID: ['Indonesien', 'Indonesia'], CA: ['Kanada', 'Canada'], AU: ['Australien', 'Australia'],
    BR: ['Brasilien', 'Brazil'], IN: ['Indien', 'India'], IL: ['Israel', 'Israel'], RS: ['Serbien', 'Serbia'], BA: ['Bosnien', 'Bosnia'] };
  var FACETS = ['geschlecht', 'land', 'sprache', 'alter', 'gast', 'gastjahr', 'kanal', 'ort', 'interesse', 'label', 'hat', 'stufe'];
  var SORTS = ['relevanz', 'punkte', 'name', 'letzte'];
  var CSS = '.at{position:absolute;inset:0;overflow:auto;background:radial-gradient(1200px 600px at 80% -10%,#2a1f4d,#12131f 60%);color:#eef0fb;font:17px/1.5 system-ui,sans-serif}' +
    '.at-in{max-width:1180px;margin:0 auto;padding:26px 22px 60px}' +
    '.at h2{margin:0 0 4px;font-size:28px;background:linear-gradient(120deg,#9d8cff,#3ddcff);-webkit-background-clip:text;background-clip:text;color:transparent}' +
    '.at-sub{opacity:.78;margin:0 0 12px}.at-mut{opacity:.65}.at-err{color:#ff8a98}' +
    '.at-search{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.at-search input[type=search]{flex:1;min-width:260px;padding:11px 16px;border-radius:14px;border:1px solid #4a4380;background:#0c0d18;color:#f2f3fb;font:17px system-ui}' +
    '.at button.b{padding:8px 16px;border-radius:999px;border:1px solid #4a4380;background:#1c1a35;color:#f2f3fb;font:600 15px system-ui;cursor:pointer}.at button.b:hover{border-color:#9d8cff}' +
    '.at button.pri{background:linear-gradient(120deg,#6b56f0,#1b9fd0);border-color:transparent}.at button:focus-visible,.at input:focus-visible,.at select:focus-visible,.at a:focus-visible{outline:2px solid #9d8cff;outline-offset:2px}' +
    '.at label.chk{display:inline-flex;gap:6px;align-items:center;font-size:15px;cursor:pointer}' +
    '.at-tabs{display:flex;gap:6px;margin:14px 0 8px;border-bottom:1px solid #2d2a52}.at-tab{padding:8px 16px;border:0;border-bottom:3px solid transparent;background:none;color:#cfd2ee;font:600 16px system-ui;cursor:pointer}' +
    '.at-tab.on{color:#fff;border-bottom-color:#9d8cff}' +
    '.at-chips{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}.at-chip{padding:3px 11px;border-radius:999px;border:1px solid #3c3770;background:#17162c;color:#e6e7f7;font:14.5px system-ui;cursor:pointer}' +
    '.at-chip:hover{border-color:#9d8cff}.at-chip.on{background:#4a3fb0;border-color:#9d8cff;color:#fff}.at-chip.info{cursor:default;border-style:dashed}.at-chip .n{opacity:.6;margin-left:5px;font-size:13px}' +
    '.at-chip.zero{opacity:.45}.at-chip.x::after{content:" ×";opacity:.8}' +
    '.at-grid{display:grid;grid-template-columns:270px 1fr;gap:18px;margin-top:8px}@media(max-width:860px){.at-grid{grid-template-columns:1fr}}' +
    '.at-fac h4{margin:12px 0 2px;font-size:14px;text-transform:uppercase;letter-spacing:.05em;opacity:.7}.at-fac .more{background:none;border:0;color:#9d8cff;cursor:pointer;font:14px system-ui;padding:2px 0}' +
    '.at-bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:6px 0}.at select{padding:6px 10px;border-radius:10px;background:#0c0d18;color:#f2f3fb;border:1px solid #4a4380;font:15px system-ui}' +
    '.at input[type=range]{width:180px;accent-color:#9d8cff}' +
    '.at-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}' +
    '.at-card{text-align:left;border:1px solid #2f2b58;border-radius:14px;padding:11px 13px;background:rgba(20,19,40,.85);color:#eef0fb;cursor:pointer;font:15px/1.4 system-ui;animation:at-in .25s both}' +
    '.at-card:hover,.at-card.sel{border-color:#9d8cff}.at-card b{display:block;font-size:16.5px;margin-bottom:2px}.at-card .m{opacity:.72;font-size:14px}' +
    '.at-tag{display:inline-block;padding:0 7px;margin:3px 4px 0 0;border-radius:6px;background:#26234a;font-size:12.5px}.at-tag.g{background:#1c4a3c}.at-tag.v{background:#2a2a36;opacity:.8;font-style:italic}' +
    '.at-pts{height:6px;border-radius:4px;background:#24213f;margin-top:7px;overflow:hidden}.at-pts i{display:block;height:100%;background:linear-gradient(90deg,#6b56f0,#3ddcff)}' +
    '.at-det{border:1px solid #4a4380;border-radius:16px;padding:16px 18px;margin:12px 0;background:rgba(16,15,32,.95)}.at-det h3{margin:0 0 4px;font-size:22px}' +
    '.at-det h4{margin:14px 0 4px;font-size:16px;color:#b7acff}.at-kv{display:grid;grid-template-columns:max-content 1fr;gap:3px 14px;font-size:15px}.at-kv>span:nth-child(odd){opacity:.65}' +
    '.at-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.at a.lnk{color:#8fd8ff}' +
    '.at table{border-collapse:collapse;width:100%;font-size:14.5px}.at td,.at th{text-align:left;padding:4px 8px;border-bottom:1px solid #26234a;vertical-align:top}.at th{opacity:.6;font-weight:600}' +
    '.at-sec{border:1px solid #2a274d;border-radius:14px;padding:12px 15px;margin:12px 0;background:rgba(18,17,36,.8)}.at-sec h3{margin:0 0 6px;font-size:18px;color:#b7acff}' +
    '.at-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:10px 0}.at-tile{border:1px solid #2f2b58;border-radius:14px;padding:10px 14px;background:rgba(20,19,40,.85)}' +
    '.at-tile b{display:block;font-size:26px}.at-tile span{opacity:.7;font-size:14px}' +
    '.at-hb{display:grid;grid-template-columns:150px 1fr 70px;gap:8px;align-items:center;margin:3px 0;font-size:14.5px;cursor:pointer;background:none;border:0;color:inherit;width:100%;text-align:left;padding:1px 0}' +
    '.at-hb:hover .lab{color:#fff;text-decoration:underline}.at-hb .tr{height:12px;border-radius:6px;background:#1d1b36;overflow:hidden;display:flex}.at-hb .tr i{display:block;height:100%}' +
    '.at-hb .a{background:#5ee0b0}.at-hb .c{background:#7b6cf0}.at-hb .d{background:#4a4870}.at-hb .num{text-align:right;opacity:.8}' +
    '.at-ent{border-bottom:1px solid #26234a;padding:6px 0}.at-ent .t{display:inline-block;min-width:76px;font-size:12.5px;padding:0 7px;border-radius:6px;background:#2d2960;margin-right:8px;text-align:center}' +
    '@keyframes at-in{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}@media(prefers-reduced-motion:reduce){.at *{animation:none!important;transition:none!important}}';

  function fmt(s, o) { return String(s).replace(/\{(\w+)\}/g, function (_, k) { return o[k] == null ? '' : String(o[k]); }); }
  /* pure: filter state -> query string for /atlas/suche (stable key order, empty parts left out) */
  function query(st) {
    var parts = [];
    st = st || {};
    if (st.q) parts.push('q=' + encodeURIComponent(st.q));
    FACETS.forEach(function (f) { var v = (st.f && st.f[f]) || []; if (v.length) parts.push(f + '=' + encodeURIComponent(v.join(','))); });
    if (st.min) parts.push('min_punkte=' + (+st.min || 0));
    if (st.sure) parts.push('nur_belegt=1');
    if (st.sort && SORTS.indexOf(st.sort) >= 0) parts.push('sort=' + st.sort);
    if (st.seite && st.seite > 1) parts.push('seite=' + st.seite);
    return parts.join('&');
  }
  /* pure: switch one facet value on/off (returns a new state, page back to 1) */
  function toggle(st, facet, value) {
    var f = {}, k;
    for (k in (st.f || {})) if (Object.prototype.hasOwnProperty.call(st.f, k)) f[k] = st.f[k].slice();
    var list = f[facet] || [], i = list.indexOf(value);
    if (i >= 0) list.splice(i, 1); else list.push(value);
    f[facet] = list;
    return { q: st.q || '', f: f, min: st.min || 0, sure: !!st.sure, sort: st.sort || '', seite: 1 };
  }
  /* pure: the 'gewaehlt' block of an answer -> filter state (only known facets, copies) */
  function adoptFilters(g) { var f = {}; FACETS.forEach(function (k) { if (g && g[k] && g[k].length) f[k] = g[k].slice(); }); return f; }
  /* pure: data points -> bar width in % (log scale, so a few very rich profiles do not squash all others) */
  function barPct(n, max) { n = +n || 0; max = +max || 0; if (n <= 0 || max <= 0) return 0; return Math.max(3, Math.min(100, Math.round(100 * Math.log(1 + n) / Math.log(1 + max)))); }
  function li(lang) { return lang === 'en' ? 1 : 0; }
  function langName(code, lang) { return LANGS[code] ? LANGS[code][li(lang)] : String(code || '').toUpperCase(); }
  function landName(code, lang) { return LANDS[code] ? LANDS[code][li(lang)] : String(code || ''); }
  /* pure: gender + its source -> short text ("weiblich (vermutet (Vorname))" only when guessed) */
  function genderText(g, gq, S) { var t = S['g_' + (g === 'w' || g === 'm' ? g : 'u')]; return gq === 'vorname' ? t + ' · ' + S.g_guess : t; }
  function facetLabel(f, v, S, lang) {
    if (f === 'geschlecht') return S['g_' + v] || v;
    if (f === 'land') return landName(v, lang) + ' (' + v + ')';
    if (f === 'sprache') return langName(v, lang);
    if (f === 'gast') return v === 'ja' ? S.ja : S.nein;
    if (f === 'alter') return S['ag_' + v] || v;
    if (f === 'hat') return S['h_' + v] || v;
    if (f === 'stufe') return S['st_' + v] || v;
    return String(v);
  }
  /* pure: an understood filter token from the search ("geschlecht:w", "sprache:en", "land:DE") -> readable text */
  function tokenText(tok, S, lang) {
    var m = /^(\w+):(.*)$/.exec(String(tok || '')); if (!m) return String(tok || '');
    if (FACETS.indexOf(m[1]) >= 0) return (S['f_' + m[1]] || m[1]) + ': ' + facetLabel(m[1], m[2], S, lang);
    return String(tok);
  }

  function mount(node, o) {
    o = o || {}; var lang = o.lang === 'en' ? 'en' : 'de', S = STR[lang], doc = node.ownerDocument || root.document;
    var base = o.api !== undefined ? o.api : (root.location ? root.location.protocol + '//' + root.location.hostname + ':8881' : '');
    css(doc);
    function E(tag, cls, txt) { var e = doc.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
    function btn(label, cls, fn) { var b = E('button', 'b' + (cls ? ' ' + cls : ''), label); b.type = 'button'; if (fn) b.onclick = fn; return b; }
    function api(path) { return root.fetch(base + '/atlas/' + path).then(function (r) { return r.json(); }); }

    node.textContent = '';
    var wrap = E('div', 'at'), inn = E('div', 'at-in'); wrap.appendChild(inn); node.appendChild(wrap);
    inn.appendChild(E('h2', null, S.title)); inn.appendChild(E('p', 'at-sub', S.sub));
    var sbar = E('div', 'at-search'), inp = E('input'); inp.type = 'search'; inp.placeholder = S.ph[0]; inp.setAttribute('aria-label', S.go); inp.maxLength = 300;
    var sureBox = E('label', 'chk'), sure = E('input'); sure.type = 'checkbox'; sureBox.appendChild(sure); sureBox.appendChild(E('span', null, S.only_sure)); sureBox.title = S.only_sure_d;
    sbar.appendChild(inp); sbar.appendChild(btn(S.go, 'pri', function () { submit(); })); sbar.appendChild(sureBox);
    sbar.appendChild(btn(S.clear, '', function () { inp.value = ''; sure.checked = false; st = { q: '', f: {}, min: 0, sure: false, sort: '', seite: 1 }; wq = ''; go(); }));
    inn.appendChild(sbar);
    var tabs = E('div', 'at-tabs'), body = E('div');
    inn.appendChild(tabs); inn.appendChild(body);
    var tab = 'people', st = { q: '', f: {}, min: 0, sure: false, sort: '', seite: 1 }, wq = '', wtyp = '', seq = 0, phI = 0, detailId = null, last = null, opened = {};
    [['people', 't_people'], ['world', 't_world'], ['over', 't_over']].forEach(function (t) {
      var b = E('button', 'at-tab' + (t[0] === tab ? ' on' : ''), S[t[1]]); b.type = 'button'; b.setAttribute('data-tab', t[0]);
      b.onclick = function () { tab = t[0]; Array.prototype.forEach.call(tabs.children, function (x) { x.classList.toggle('on', x.getAttribute('data-tab') === tab); }); inp.value = tab === 'world' ? wq : st.q; inp.placeholder = tab === 'world' ? S.w_ph : S.ph[phI]; go(); };
      tabs.appendChild(b);
    });
    inp.onkeydown = function (e) { if (e.key === 'Enter') submit(); };
    sure.onchange = function () { st = { q: st.q, f: st.f, min: st.min, sure: sure.checked, sort: st.sort, seite: 1 }; if (tab === 'people') go(); };
    function submit() { if (tab === 'world') { wq = inp.value.trim(); wtyp = ''; } else { st = { q: inp.value.trim(), f: st.f, min: st.min, sure: st.sure, sort: '', seite: 1 }; if (tab === 'over') { tab = 'people'; markTab(); } } go(); }
    function markTab() { Array.prototype.forEach.call(tabs.children, function (x) { x.classList.toggle('on', x.getAttribute('data-tab') === tab); }); }
    function msg(text, cls) { body.textContent = ''; body.appendChild(E('p', cls || 'at-mut', text)); }
    function go() { if (tab === 'people') return people(false); if (tab === 'world') return world(); return over(); }

    /* ---------- people ---------- */
    function people(append) {
      var my = ++seq; if (!append) msg(S.loading);
      return api('suche?' + query(st) + (lang === 'en' ? '&lang=en' : '')).then(function (d) {
        if (my !== seq) return;
        if (!d || d.error) return msg(S.down, 'at-err');
        if (!d.bereit) { msg(S.building); root.setTimeout(function () { if (my === seq) people(false); }, 3000); return; }
        if (append && last) { last.treffer = last.treffer.concat(d.treffer); last.seite = d.seite; d = last; } else last = d;
        if (!append) adopt(d);
        renderPeople(d);
      }, function () { if (my === seq) msg(S.down, 'at-err'); });
    }
    function renderPeople(d) {
      body.textContent = '';
      if ((d.verstanden || []).length) {
        var vc = E('div', 'at-chips'); vc.appendChild(E('span', 'at-mut', S.understood));
        d.verstanden.forEach(function (v) {
          var m = /^(\w+):(.*)$/.exec(v.filter || ''), own = !v.extern && m;
          var c = E('button', 'at-chip ' + (own ? 'on x' : 'info'), v.text + ' → ' + tokenText(v.filter, S, lang) + (v.extern ? ' (' + S.ext + ')' : '')); c.type = 'button';
          if (own) c.onclick = function () { st = toggle(st, m[1], m[2]); people(false); };
          vc.appendChild(c);
        });
        body.appendChild(vc);
      }
      if (d.suchquelle === 'eigene' && d.rest) body.appendChild(E('p', 'at-mut', S.own_search));
      if (d.gekappt) body.appendChild(E('p', 'at-mut', fmt(S.capped, { n: 2000 })));
      var grid = E('div', 'at-grid'), fac = E('div', 'at-fac'), main = E('div');
      grid.appendChild(fac); grid.appendChild(main); body.appendChild(grid);
      FACETS.forEach(function (f) {
        var items = (d.facetten && d.facetten[f]) || []; if (!items.length) return;
        fac.appendChild(E('h4', null, S['f_' + f]));
        var box = E('div', 'at-chips'), lim = opened[f] ? 60 : 8;
        items.forEach(function (it, i) {
          if (i >= lim && !it.an) return;
          var c = E('button', 'at-chip' + (it.an ? ' on' : '') + (it.n === 0 ? ' zero' : '')); c.type = 'button';
          c.appendChild(E('span', null, facetLabel(f, it.wert, S, lang))); c.appendChild(E('span', 'n', String(it.n)));
          c.onclick = function () { st = toggle(st, f, it.wert); people(false); };
          box.appendChild(c);
        });
        fac.appendChild(box);
        if (items.length > 8) { var mb = E('button', 'more', opened[f] ? S.show_less : S.show_more); mb.type = 'button'; mb.onclick = function () { opened[f] = !opened[f]; renderPeople(d); }; fac.appendChild(mb); }
      });
      var bar = E('div', 'at-bar');
      bar.appendChild(E('b', null, d.total === 1 ? S.hits1 : fmt(S.hits, { n: d.total })));
      var sel = E('select'); sel.setAttribute('aria-label', S.sort);
      SORTS.forEach(function (s) { if (s === 'relevanz' && !d.rest) return; var op = E('option', null, S['s_' + s]); op.value = s; if (d.sort === s) op.selected = true; sel.appendChild(op); });
      sel.onchange = function () { st.sort = sel.value; st.seite = 1; people(false); };
      bar.appendChild(sel);
      var rl = E('label', 'chk'), rg = E('input'), rt = E('span', null, fmt(S.min_pts, { n: st.min || 0 }));
      rg.type = 'range'; rg.min = '0'; rg.max = '60'; rg.step = '1'; rg.value = String(st.min || 0); rg.setAttribute('aria-label', fmt(S.min_pts, { n: '' }));
      rg.oninput = function () { rt.textContent = fmt(S.min_pts, { n: rg.value }); };
      rg.onchange = function () { st.min = +rg.value; st.seite = 1; people(false); };
      rl.appendChild(rg); rl.appendChild(rt); bar.appendChild(rl);
      main.appendChild(bar);
      var det = E('div'); main.appendChild(det);
      if (!d.treffer.length) { main.appendChild(E('p', 'at-mut', S.none)); return; }
      var cards = E('div', 'at-cards');
      d.treffer.forEach(function (p) { cards.appendChild(card(p, d.max_punkte, det)); });
      main.appendChild(cards);
      if (d.seite < d.seiten) main.appendChild(E('div', 'at-row')).appendChild(btn(S.more, '', function () { st.seite = (d.seite || 1) + 1; people(true); }));
      if (detailId) showDetail(detailId, det);
    }
    /* words the bridge understood itself (gender/language) become normal filter chips; only the rest stays in the search line */
    function adopt(d) {
      var own = (d.verstanden || []).filter(function (v) { return !v.extern; });
      if (!own.length) return;
      st = { q: d.rest || '', f: adoptFilters(d.gewaehlt), min: st.min, sure: st.sure, sort: st.sort, seite: 1 };
      inp.value = st.q;
    }
    function card(p, max, det) {
      var c = E('button', 'at-card' + (detailId === p.id ? ' sel' : '')); c.type = 'button';
      c.appendChild(E('b', null, p.name));
      var where = (p.orte || []).slice(0, 1).concat(p.land ? [p.land] : []).join(' · ');
      var meta = [where, p.alter != null ? fmt(S.age, { n: p.alter }) : '', p.org].filter(Boolean).join(' · ');
      if (meta) c.appendChild(E('div', 'm', meta));
      var tags = E('div');
      tags.appendChild(E('span', 'at-tag' + (p.gq === 'vorname' ? ' v' : ''), genderText(p.g, p.gq, S)));
      (p.sprachen || []).slice(0, 4).forEach(function (s) { var t = E('span', 'at-tag' + (s.q === 'land' ? ' v' : ' g'), langName(s.c, lang) + (s.q === 'land' ? ' ?' : '')); t.title = S['q_' + s.q] || s.q; tags.appendChild(t); });
      if (p.gast) tags.appendChild(E('span', 'at-tag g', S.guest + (p.gastjahre && p.gastjahre.length ? ' ' + p.gastjahre.join(', ') : '')));
      if (p.geb_bald) tags.appendChild(E('span', 'at-tag', S.bday));
      c.appendChild(tags);
      c.appendChild(E('div', 'm', fmt(S.pts, { n: p.punkte }) + ' · ' + (S['st_' + p.stufe] || p.stufe) + (p.letzte ? ' · ' + fmt(S.last, { d: p.letzte }) : '')));
      var pb = E('div', 'at-pts'), pi = E('i'); pi.style.width = barPct(p.punkte, max) + '%'; pb.appendChild(pi); c.appendChild(pb);
      c.onclick = function () { detailId = p.id; Array.prototype.forEach.call(c.parentNode.children, function (x) { x.classList.remove('sel'); }); c.classList.add('sel'); showDetail(p.id, det); };
      return c;
    }
    function showDetail(id, host) {
      host.textContent = ''; var box = E('div', 'at-det'); box.appendChild(E('p', 'at-mut', S.loading)); host.appendChild(box);
      api('person?id=' + encodeURIComponent(id)).then(function (p) { renderDetail(p, box); try { box.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ } }, function () { box.textContent = S.down; });
    }
    function quelle(q, map) { return S[(map || 'q_') + q] || q || ''; }
    function renderDetail(p, box) {
      box.textContent = '';
      if (!p || p.error) { box.appendChild(E('p', 'at-err', (p && p.error) || S.down)); return; }
      var head = E('div', 'at-row'); head.appendChild(E('h3', null, p.name)); var sp = E('span'); sp.style.flex = '1'; head.appendChild(sp);
      var a = E('a', 'lnk', S.d_open); a.href = p.link; a.target = '_blank'; a.rel = 'noopener noreferrer'; head.appendChild(a);
      head.appendChild(btn(S.d_close, '', function () { detailId = null; box.remove(); })); box.appendChild(head);
      box.appendChild(E('h4', null, S.d_card));
      var kv = E('div', 'at-kv');
      function row(k, v) { kv.appendChild(E('span', null, k)); kv.appendChild(E('span', null, v == null || v === '' ? S.d_none : String(v))); }
      row(S.d_gender, p.g ? genderText(p.g, p.gq, S) + (p.gq === 'angegeben' ? ' · ' + S.g_stated : '') : S.d_unknown);
      row(S.d_lang, (p.sprachen || []).map(function (s) { return langName(s.c, lang) + ' (' + quelle(s.q) + ')'; }).join(', '));
      row(S.d_land, (p.laender || []).map(function (s) { return landName(s.c, lang) + ' (' + quelle(s.q, 'lq_') + ')'; }).join(', '));
      row(S.d_age, p.alter != null ? fmt(S.age, { n: p.alter }) : '');
      row(S.d_pts, p.punkte != null ? p.punkte + ' · ' + (S['st_' + p.stufe] || p.stufe) : '');
      row(S.guest, p.gast ? S.ja + (p.gastjahre && p.gastjahre.length ? ' (' + p.gastjahre.join(', ') + ')' : '') : S.nein);
      row(S.d_notes, p.notizen); row(S.d_texts, p.nachrichtenauszuege);
      box.appendChild(kv);
      var kinds = Object.keys(p.felder || {});
      if (kinds.length) {
        box.appendChild(E('h4', null, S.d_fields)); box.appendChild(E('p', 'at-mut', S.d_hint));
        var t = E('table'), hr = E('tr'); [S.d_fields, '', S.d_source, S.d_sure].forEach(function (h) { hr.appendChild(E('th', null, h)); }); t.appendChild(hr);
        kinds.forEach(function (k) { p.felder[k].forEach(function (f) {
          var r = E('tr'); r.appendChild(E('td', null, S['k_' + k] || k)); r.appendChild(E('td', null, f.wert + (f.label ? ' (' + f.label + ')' : '') + (f.abgeleitet ? ' · ' + S.d_derived : '')));
          r.appendChild(E('td', 'at-mut', f.quelle)); r.appendChild(E('td', 'at-mut', Math.round((f.sicherheit || 0) * 100) + ' %')); t.appendChild(r);
        }); });
        box.appendChild(t);
      }
      if ((p.orte || []).length) {
        box.appendChild(E('h4', null, S.d_places)); var to = E('table');
        p.orte.forEach(function (x) { var r = E('tr'); r.appendChild(E('td', null, x.art)); r.appendChild(E('td', null, [x.strasse, [x.plz, x.ort].filter(Boolean).join(' '), x.land].filter(Boolean).join(', ') + (x.abgeleitet ? ' · ' + S.d_derived : ''))); r.appendChild(E('td', 'at-mut', x.quelle)); to.appendChild(r); });
        box.appendChild(to);
      }
      if ((p.kanaele || []).length) {
        box.appendChild(E('h4', null, S.d_channels)); var tk = E('table');
        p.kanaele.forEach(function (x) { var r = E('tr'); r.appendChild(E('td', null, x.plattform)); r.appendChild(E('td', null, x.handle)); r.appendChild(E('td', 'at-mut', x.gesichert ? S.d_safe : x.nur_vermutet ? S.d_cand : '')); tk.appendChild(r); });
        box.appendChild(tk);
      }
      function chips(title, list, key) { if (!list || !list.length) return; box.appendChild(E('h4', null, title)); var c = E('div', 'at-chips'); list.forEach(function (x) { c.appendChild(E('span', 'at-chip info', x[key])); }); box.appendChild(c); }
      chips(S.d_interests, p.interessen, 'thema'); chips(S.d_labels, p.labels, 'label');
      (p.zusammenfassungen || []).forEach(function (z, i) { if (i === 0) box.appendChild(E('h4', null, S.d_summ)); var d = E('div', 'at-sec'); d.appendChild(E('div', 'at-mut', [z.plattform, z.von && z.bis ? z.von + ' – ' + z.bis : '', z.wann].filter(Boolean).join(' · '))); d.appendChild(E('div', null, z.text)); box.appendChild(d); });
      var ip = (p.interaktionen && p.interaktionen.je_plattform) || {}, ik = Object.keys(ip);
      if (ik.length) {
        box.appendChild(E('h4', null, S.d_inter));
        box.appendChild(E('p', null, ik.map(function (k) { return k + ': ' + ip[k]; }).join(' · ')));
        box.appendChild(E('div', 'at-mut', S.d_lastn));
        var tl = E('table'); (p.interaktionen.letzte || []).forEach(function (x) { var r = E('tr'); r.appendChild(E('td', null, x.wann)); r.appendChild(E('td', null, x.plattform)); r.appendChild(E('td', 'at-mut', x.richtung)); tl.appendChild(r); });
        box.appendChild(tl);
      }
    }

    /* ---------- world ---------- */
    function world() {
      var my = ++seq; msg(S.loading);
      api('welt?q=' + encodeURIComponent(wq) + (wtyp ? '&typ=' + encodeURIComponent(wtyp) : '')).then(function (w) { if (my === seq) renderWorld(w); }, function () { if (my === seq) msg(S.down, 'at-err'); });
    }
    function sec(title) { var s = E('div', 'at-sec'); s.appendChild(E('h3', null, title)); body.appendChild(s); return s; }
    function renderWorld(w) {
      body.textContent = '';
      if (!w || w.error) return msg(S.down, 'at-err');
      var types = Object.keys(w.typen || {});
      if (types.length) {
        var tc = E('div', 'at-chips'), all = E('button', 'at-chip' + (!wtyp ? ' on' : ''), S.w_all); all.type = 'button'; all.onclick = function () { wtyp = ''; world(); }; tc.appendChild(all);
        types.forEach(function (t) { var c = E('button', 'at-chip' + (wtyp === t ? ' on' : '')); c.type = 'button'; c.appendChild(E('span', null, t)); c.appendChild(E('span', 'n', String(w.typen[t]))); c.onclick = function () { wtyp = wtyp === t ? '' : t; world(); }; tc.appendChild(c); });
        body.appendChild(tc);
      }
      var any = false;
      if ((w.menschen || []).length) {
        any = true; var sm = sec(S.w_people), mc = E('div', 'at-chips');
        w.menschen.forEach(function (m) { var c = E('button', 'at-chip', m.name); c.type = 'button'; c.onclick = function () { detailId = m.id; tab = 'people'; markTab(); st = { q: m.name, f: {}, min: 0, sure: st.sure, sort: '', seite: 1 }; inp.value = m.name; people(false); }; mc.appendChild(c); });
        sm.appendChild(mc);
      }
      if ((w.entitaeten || []).length) {
        any = true; var se = sec(S.w_ent);
        w.entitaeten.forEach(function (e) {
          var r = E('div', 'at-ent'); r.appendChild(E('span', 't', e.typ)); r.appendChild(E('b', null, e.name));
          var info = [e.kinder ? fmt(S.w_children, { n: e.kinder }) : '', e.verweise ? fmt(S.w_refs, { n: e.verweise }) : '', e.eltern ? fmt(S.w_parent, { p: e.eltern }) : '', (e.aliase || []).join(', ')].filter(Boolean).join(' · ');
          if (info) r.appendChild(E('div', 'at-mut', info)); se.appendChild(r);
        });
      }
      if ((w.graph || []).length) {
        any = true; var sg = sec(S.w_graph);
        w.graph.forEach(function (g) { var r = E('div', 'at-ent'); r.appendChild(E('span', 't', g.art)); r.appendChild(E('b', null, g.label)); r.appendChild(E('div', 'at-mut', (g.nachbarn || []).map(function (n) { return n.art + ' → ' + n.zu; }).join(' · '))); sg.appendChild(r); });
      }
      if ((w.artefakte || []).length) {
        any = true; var sa = sec(S.w_art);
        w.artefakte.forEach(function (x) { var r = E('div', 'at-ent'); r.appendChild(E('span', 't', x.typ)); r.appendChild(E('b', null, x.name)); r.appendChild(E('div', 'at-mut', [x.zweck, x.status !== 'aktiv' ? x.status : ''].filter(Boolean).join(' · '))); sa.appendChild(r); });
      }
      if ((w.lernprozesse || []).length) {
        any = true; var sl = sec(wq ? S.w_lern : S.w_recent);
        w.lernprozesse.forEach(function (x) { var r = E('div', 'at-ent'); r.appendChild(E('span', 't', x.art)); r.appendChild(E('b', null, x.titel)); r.appendChild(E('div', 'at-mut', [x.zeit, x.gilt_fuer, x.status !== 'aktiv' ? x.status : ''].filter(Boolean).join(' · '))); sl.appendChild(r); });
      }
      var kk = Object.keys(w.kommunikation || {});
      if (kk.length) { any = true; sec(S.w_komm).appendChild(E('p', null, kk.map(function (k) { return k + ': ' + w.kommunikation[k]; }).join(' · '))); }
      if (!any) body.appendChild(E('p', 'at-mut', S.w_none));
    }

    /* ---------- overview ---------- */
    function over() {
      var my = ++seq; msg(S.loading);
      api('ueberblick').then(function (u) {
        if (my !== seq) return;
        if (!u || u.error) return msg(S.down, 'at-err');
        if (!u.bereit) { msg(S.building); root.setTimeout(function () { if (my === seq) over(); }, 3000); return; }
        renderOver(u);
      }, function () { if (my === seq) msg(S.down, 'at-err'); });
    }
    function hbar(host, label, parts, total, max, onClick) {   /* parts: [[n, cls]] stacked */
      var b = E('button', 'at-hb'); b.type = 'button'; b.appendChild(E('span', 'lab', label));
      var tr = E('span', 'tr'); parts.forEach(function (p) { var i = E('i', p[1]); i.style.width = (max ? Math.round(1000 * p[0] / max) / 10 : 0) + '%'; tr.appendChild(i); });
      b.appendChild(tr); b.appendChild(E('span', 'num', String(total)));
      if (onClick) b.onclick = onClick; else b.disabled = true;
      host.appendChild(b);
    }
    function filterGo(f, v) { st = toggle({ q: '', f: {}, min: 0, sure: st.sure, sort: '', seite: 1 }, f, v); inp.value = ''; tab = 'people'; markTab(); inp.placeholder = S.ph[phI]; people(false); }
    function renderOver(u) {
      body.textContent = '';
      var tiles = E('div', 'at-tiles');
      [[u.personen, S.o_people], [u.datenpunkte, S.o_points], [u.gaeste, S.o_guests], [u.mit_geburtsjahr, S.o_birth], [u.personen_sprache_nachrichten, S.o_lang_msg]].forEach(function (t) {
        var d = E('div', 'at-tile'); d.appendChild(E('b', null, String(t[0] == null ? '–' : t[0]))); d.appendChild(E('span', null, t[1])); tiles.appendChild(d);
      });
      body.appendChild(tiles);
      body.appendChild(E('p', 'at-mut', S.o_click + ' ' + fmt(S.o_stand, { s: u.stand }) + ' · ' + fmt(S.o_names, { n: u.vornamen })));
      var g = u.geschlecht || {}, sg = sec(S.o_gender), gmax = Math.max(g.w || 0, g.m || 0, g.u || 0);
      sg.appendChild(E('p', 'at-mut', fmt(S.o_gender_d, { a: (g.w_angegeben || 0) + (g.m_angegeben || 0) })));
      hbar(sg, S.g_w, [[g.w_angegeben || 0, 'a'], [g.w_vorname || 0, 'c']], g.w || 0, gmax, function () { filterGo('geschlecht', 'w'); });
      hbar(sg, S.g_m, [[g.m_angegeben || 0, 'a'], [g.m_vorname || 0, 'c']], g.m || 0, gmax, function () { filterGo('geschlecht', 'm'); });
      hbar(sg, S.g_u, [[g.u || 0, 'd']], g.u || 0, gmax, function () { filterGo('geschlecht', 'u'); });
      var sl = sec(S.o_lands), lmax = (u.laender && u.laender[0] && u.laender[0].n) || 0;
      sl.appendChild(E('p', 'at-mut', S.o_lands_d + ' ' + fmt(S.o_nolands, { n: u.ohne_land })));
      (u.laender || []).forEach(function (l) { hbar(sl, landName(l.c, lang) + ' (' + l.c + ')', [[l.belegt, 'a'], [l.n - l.belegt, 'd']], l.n, lmax, function () { filterGo('land', l.c); }); });
      var sp = sec(S.o_langs), smax = (u.sprachen && u.sprachen[0] && u.sprachen[0].n) || 0;
      sp.appendChild(E('p', 'at-mut', S.o_langs_d));
      (u.sprachen || []).forEach(function (l) { hbar(sp, langName(l.c, lang), [[l.angegeben + l.nachrichten, 'a'], [l.land, 'd']], l.n, smax, function () { filterGo('sprache', l.c); }); });
      var sd = sec(S.o_density), dmax = 0; (u.stufen || []).forEach(function (x) { dmax = Math.max(dmax, x.n); });
      (u.stufen || []).forEach(function (x) { hbar(sd, S['st_' + x.s] || x.s, [[x.n, 'c']], x.n, dmax, function () { filterGo('stufe', x.s); }); });
      var sa = sec(S.o_ages), amax = 0; (u.alter || []).forEach(function (x) { if (x.ag !== 'unbekannt') amax = Math.max(amax, x.n); });
      (u.alter || []).forEach(function (x) { if (x.ag !== 'unbekannt') hbar(sa, S['ag_' + x.ag] || x.ag, [[x.n, 'c']], x.n, amax, function () { filterGo('alter', x.ag); }); });
      var sk = sec(S.o_channels), kmax = (u.kanaele && u.kanaele[0] && u.kanaele[0].n) || 0;
      (u.kanaele || []).forEach(function (x) { hbar(sk, x.k, [[x.n, 'c']], x.n, kmax, function () { filterGo('kanal', x.k); }); });
      var w = u.welt || {}, sw = sec(S.o_world), wt = E('div', 'at-tiles'), ents = 0;
      Object.keys(w.entitaeten || {}).forEach(function (k) { ents += w.entitaeten[k]; });
      [[ents, S.o_ent], [w.graph_knoten, S.o_nodes], [w.graph_kanten, S.o_edges], [w.verweise, S.o_refs], [w.artefakte, S.o_arte], [w.lernprozesse, S.o_lern], [w.kommunikation, S.o_komm]].forEach(function (t) {
        var d = E('div', 'at-tile'); d.appendChild(E('b', null, String(t[0] == null ? '–' : t[0]))); d.appendChild(E('span', null, t[1])); wt.appendChild(d);
      });
      sw.appendChild(wt);
      var ec = E('div', 'at-chips');
      Object.keys(w.entitaeten || {}).forEach(function (k) { var c = E('button', 'at-chip'); c.type = 'button'; c.appendChild(E('span', null, k)); c.appendChild(E('span', 'n', String(w.entitaeten[k]))); c.onclick = function () { tab = 'world'; markTab(); wq = ''; wtyp = k; inp.value = ''; inp.placeholder = S.w_ph; world(); }; ec.appendChild(c); });
      sw.appendChild(ec);
    }

    go();
    var iv = root.setInterval ? root.setInterval(function () { if (tab === 'people' && doc.activeElement !== inp && !st.q && !inp.value) { phI = (phI + 1) % S.ph.length; inp.placeholder = S.ph[phI]; } }, 6000) : null;
    return { reload: go, stop: function () { if (iv) root.clearInterval(iv); } };
  }

  function css(doc) { if (!doc.getElementById('at-css')) { var sty = doc.createElement('style'); sty.id = 'at-css'; sty.textContent = CSS; doc.head.appendChild(sty); } }
  root.MGAtlas = { mount: mount, css: css, query: query, toggle: toggle, adoptFilters: adoptFilters, barPct: barPct, langName: langName, landName: landName, genderText: genderText,
    facetLabel: facetLabel, tokenText: tokenText, fmt: fmt, FACETS: FACETS, STR: STR };
  if (typeof module !== 'undefined') module.exports = root.MGAtlas;
})(typeof window !== 'undefined' ? window : globalThis);
