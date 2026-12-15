(function(){
  'use strict';

  const API_BASE = location.protocol + '//' + location.hostname + ':8872';
  const HEADERS = { 'X-MGD': '1', 'Content-Type': 'application/json' };

  function el(tag, attrs, children){
    const e = document.createElement(tag);
    if(attrs) Object.entries(attrs).forEach(([k,v])=> k.startsWith('on') ? e.addEventListener(k.slice(2).toLowerCase(), v) : e.setAttribute(k, v));
    if(children) children.forEach(c=> e.append(c instanceof Node ? c : document.createTextNode(String(c))));
    return e;
  }

  async function api(path, opts={}){
    path = path.replace(/^\/tube(?=\/)/, '');
    if(!opts.method && /^\/(home|search|recs)(\?|$)/.test(path) && !/[?&]lang=/.test(path)){
      const ls = (LANG.content || []).map(c => 'lang=' + encodeURIComponent(c)).join('&');
      if(ls) path += (path.includes('?') ? '&' : '?') + ls;
    }
    const res = await fetch(API_BASE + '/tube' + path, { headers: HEADERS, ...opts });
    if(!res.ok) throw new Error('HTTP ' + res.status);
    return res.json();
  }

  function toast(msg, kind='info'){
    const t = el('div', { class: 'tube-toast tube-toast-' + kind }, [msg]);
    document.getElementById('tube-toasts').appendChild(t);
    const life = kind==='error' ? 8000 : 3000;
    setTimeout(()=> t.classList.add('out'), life - 220);
    setTimeout(()=> t.remove(), life);
  }

  function skeleton(){
    return el('div', { class: 'tube-skeleton' }, [
      el('div', { class: 'tube-skeleton-thumb' }),
      el('div', { class: 'tube-skeleton-line' }),
      el('div', { class: 'tube-skeleton-line short' })
    ]);
  }

  function skeletons(n){
    return Array.from({ length: n }, ()=> skeleton());
  }

  function card(item){
    const c = el('div', { class: 'tube-card', 'data-id': item.id, tabindex: '0' });
    c.addEventListener('keydown', e=>{ if(e.target===c && (e.key==='Enter' || e.key===' ')){ e.preventDefault(); c.click(); } });
    const thumb = el('div', { class: 'tube-thumb' }, [
      el('img', { src: API_BASE + '/tube/thumb?id=' + item.id, alt: '', loading: 'lazy' }),
      item.duration ? el('span', { class: 'tube-dur' }, [formatDur(item.duration)]) : null
    ].filter(Boolean));
    const info = el('div', { class: 'tube-info' }, [
      el('h4', { class: 'tube-title' }, [item.title]),
      el('p', { class: 'tube-chan' }, [item.channel]),
      el('p', { class: 'tube-meta' }, [item.views ? fmtNum(item.views)+' views' : '', item.source || 'youtube'].filter(Boolean).join(' • '))
    ]);
    c.append(thumb, info);
    c.addEventListener('click', ()=> nav('watch', { id: item.id }));
    return c;
  }

  function fmtNum(n){ return n>=1e6?(n/1e6).toFixed(1)+'M':n>=1e3?(n/1e3).toFixed(1)+'K':String(n); }
  function formatDur(s){ const h=Math.floor(s/3600), m=Math.floor((s%3600)/60), sec=s%60; return (h?h+':':'')+String(m).padStart(2,'0')+':'+String(sec).padStart(2,'0'); }

  function errorPanel(msg){
    return el('div', { class: 'tube-error' }, [
      el('p', {}, [msg]),
      el('code', {}, ['python3 guest/opt/mgd/mgd_tube.py (port 8872)'])
    ]);
  }

  const routes = {
    home: (c, p)=> views.home(c, p),
    search: (c, p)=> views.search(c, p),
    watch: (c, p)=> views.watch(c, p),
    channel: (c, p)=> views.channel(c, p),
    playlists: (c, p)=> views.playlists(c, p),
    history: (c, p)=> views.history(c, p),
    subs: (c, p)=> views.subs(c, p),
    sources: (c, p)=> views.sources(c, p),
    settings: (c, p)=> views.settings(c, p),
    taste: (c, p)=> views.taste(c, p)
  };

  function nav(view, params){
    if(window.EntityTube.ux) window.EntityTube.ux.fresh = true;
    const q = new URLSearchParams(params).toString();
    location.hash = '#tube/' + view + (q ? '/' + q : '');
  }

  function parseHash(){
    const h = location.hash.replace(/^#tube\/?/, '');
    if(!h) return { view: 'home', params: {} };
    const [view, ...rest] = h.split('/');
    const params = {};
    rest.join('/').split('&').forEach(kv=>{ const [k,v]=kv.split('='); if(k) params[k]=decodeURIComponent(v||''); });
    return { view, params };
  }

  let routeToken = 0;
  async function router(){
    const { view, params } = parseHash();
    const main = document.getElementById('tube-main');
    const ux = window.EntityTube.ux;
    const fresh = !!(ux && ux.fresh);
    if(ux){ ux.fresh = false; ux.beforeRoute(view); }
    if(fresh){ try { sessionStorage.removeItem('tube:n:' + location.hash); } catch(e) {} }
    const shell = document.getElementById('tube-root');
    const gridView = ['home', 'search', 'channel', 'history'].includes(view);
    const place = ()=>{
      main.innerHTML = '';
      if(gridView) main.appendChild(el('div', { class: 'tube-grid' }, skeletons(8)));
      else main.appendChild(skeleton());
    };
    if(ux) await ux.swap(place); else place();
    if(shell) shell.classList.add('is-loading');
    // render into a detached box: a slow earlier route must never overwrite a newer one
    const box = el('div');
    const mine = ++routeToken;
    try{
      const fn = routes[view] || routes.home;
      await fn(box, params);
    }catch(e){
      box.innerHTML = '';
      box.appendChild(errorPanel(EntityTube.t('common.error') + ': ' + e.message));
    }
    if(mine !== routeToken) return;
    main.replaceChildren(...box.childNodes);
    if(shell) shell.classList.remove('is-loading');
    if(ux){ ux.apply(); ux.restoreScroll(fresh); }
  }

  const views = {};

  const LANG = {
    code: 'en',
    ui: 'en',
    content: ['en']
  };

  function initLang(){
    const saved = localStorage.getItem('tube:lang');
    if(saved) Object.assign(LANG, JSON.parse(saved));
  }

  function saveLang(){
    localStorage.setItem('tube:lang', JSON.stringify(LANG));
    postSettings();
  }

  async function postSettings(){
    try{ await api('/settings', { method: 'POST', body: JSON.stringify({ langs: LANG.content, ui: LANG.ui }) }); }
    catch(e){ console.warn('settings save failed', e); }
  }

  function buildMasthead(){
    const logo = el('div', { class: 'tube-logo' }, [
      el('button', { class: 'tube-btn tube-btn-icon tube-navtoggle', type: 'button', 'aria-label': EntityTube.t('nav.toggle'),
        'aria-expanded': 'true', onclick: ()=> EntityTube.ux && EntityTube.ux.toggleNav() }, [
        el('svg', { viewBox: '0 0 24 24', width: 20, height: 20 }, [el('path', { fill: 'currentColor', d: 'M3 6h18v2H3zm0 5h18v2H3zm0 5h18v2H3z' })])
      ]),
      el('svg', { class: 'tube-badge', viewBox: '0 0 24 24', width: 28, height: 28 }, [
        el('path', { fill: '#c81e28', d: 'M8 5v14l11-7-11-7z' })
      ]),
      el('span', { class: 'tube-wordmark' }, ['EntityTube'])
    ]);

    const search = el('div', { class: 'tube-search' }, [
      el('input', { type: 'text', id: 'tube-search-in', placeholder: EntityTube.t('search.placeholder'), 'aria-label': EntityTube.t('search.placeholder') }),
      el('button', { id: 'tube-search-btn', class: 'tube-btn' }, [EntityTube.t('common.search')])
    ]);

    const langBtn = el('button', { id: 'tube-lang-btn', class: 'tube-btn tube-lang-btn', 'aria-label': EntityTube.t('lang.label') }, [
      el('span', { id: 'tube-lang-code' }, [LANG.ui.toUpperCase()]),
      el('svg', { class: 'tube-chev', viewBox: '0 0 24 24', width: 16, height: 16 }, [
        el('path', { fill: 'currentColor', d: 'M7 10l5 5 5-5z' })
      ])
    ]);

    const UI_LANGS = 'en de fr es it pt nl pl ru uk tr ar he fa hi ja ko zh'.split(' ');
    const langPanel = el('div', { id: 'tube-lang-panel', class: 'tube-lang-panel hidden' }, [
      el('select', { id: 'tube-ui-quick', class: 'tube-lang-filter', 'aria-label': EntityTube.t('lang.label'), onchange: e=>{ LANG.ui = e.target.value; LANG.content = [e.target.value]; saveLang(); location.reload(); } },
        UI_LANGS.map(c=>{ const l = (window.TUBE_LANGS || []).find(x=>x.code===c); return el('option', { value: c, selected: LANG.ui===c }, [l ? l.native + ' (' + l.en + ')' : c]); })),
      el('input', { type: 'text', id: 'tube-lang-filter', placeholder: EntityTube.t('lang.filter'), class: 'tube-lang-filter', oninput: ()=>renderLangList() }),
      el('div', { id: 'tube-lang-list', class: 'tube-lang-list' })
    ]);

    function renderLangList(){
      const filter = document.getElementById('tube-lang-filter').value.toLowerCase();
      const list = document.getElementById('tube-lang-list');
      list.innerHTML = '';
      (window.TUBE_LANGS || []).filter(l=>
        l.en.toLowerCase().includes(filter) || l.native.toLowerCase().includes(filter) || l.code.toLowerCase().includes(filter)
      ).forEach(l=>{
        const uiSel = LANG.ui === l.code;
        const contSel = LANG.content.includes(l.code);
        const row = el('label', { class: 'tube-lang-row' + (uiSel?' ui-sel':'') + (contSel?' cont-sel':'') }, [
          el('input', { type: 'radio', name: 'tube-ui-lang', value: l.code, checked: uiSel, onchange: ()=>{ LANG.ui=l.code; LANG.content=[l.code]; saveLang(); location.reload(); } }),
          el('input', { type: 'checkbox', class: 'tube-lang-cont', value: l.code, checked: contSel, onchange: e=>{ if(e.target.checked){ if(LANG.content.length<10) LANG.content.push(l.code); else e.target.checked=false; } else LANG.content=LANG.content.filter(c=>c!==l.code); saveLang(); updateLangUI(); } }),
          el('span', { class: 'tube-lang-name' }, [l.en + ' (' + l.native + ')']),
          l.rtl ? el('span', { class: 'tube-lang-rtl' }, ['RTL']) : null
        ].filter(Boolean));
        list.appendChild(row);
      });
    }

    function updateLangUI(){
      document.getElementById('tube-lang-code').textContent = LANG.ui.toUpperCase();
      renderLangList();
      document.documentElement.dir = ['ar','he','fa','ur'].includes(LANG.ui) ? 'rtl' : 'ltr';
    }

    langBtn.addEventListener('click', e=>{
      e.stopPropagation();
      langPanel.classList.toggle('hidden');
      if(!langPanel.classList.contains('hidden')){
        document.getElementById('tube-lang-filter').focus();
        renderLangList();
      }
    });
    langPanel.addEventListener('click', e=>e.stopPropagation());
    document.addEventListener('click', ()=> langPanel.classList.add('hidden'));

    const densBtn = el('button', { class: 'tube-btn tube-btn-icon tube-dens-btn', type: 'button', 'aria-label': EntityTube.t('settings.density'),
      title: EntityTube.t('settings.density'), onclick: ()=> EntityTube.ux && EntityTube.ux.cycleDensity() }, [
      el('svg', { viewBox: '0 0 24 24', width: 20, height: 20 }, [el('path', { fill: 'currentColor', d: 'M3 3h8v8H3zm10 0h8v8h-8zM3 13h8v8H3zm10 0h8v8h-8z' })])
    ]);
    const tools = el('div', { class: 'tube-tools' }, [densBtn, langBtn, langPanel]);
    return el('header', { class: 'tube-masthead' }, [logo, search, tools]);
  }

  function buildNav(){
    const items = [
      { id: 'home', icon: 'home', label: 'nav.home' },
      { id: 'history', icon: 'history', label: 'nav.history' },
      { id: 'playlists', icon: 'list', label: 'nav.playlists' },
      { id: 'subs', icon: 'subscriptions', label: 'nav.subs' },
      { id: 'sources', icon: 'source', label: 'nav.sources' },
      { id: 'settings', icon: 'settings', label: 'nav.settings' },
      { id: 'taste', icon: 'psychology', label: 'nav.taste' }
    ];
    const svg = {
      home: '<path d="M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z"/>',
      history: '<path d="M13 3c-4.97 0-9 4.03-9 9H1l3.89 3.89.07.14L9 12H6c0-3.87 3.13-7 7-7s7 3.13 7 7-3.13 7-7 7c-1.93 0-3.68-.79-4.94-2.06l-1.42 1.42C8.27 19.99 10.51 21 13 21c4.97 0 9-4.03 9-9s-4.03-9-9-9zm-1 5v5l4.28 2.54.72-1.21-3.5-2.08V8H12z"/>',
      list: '<path d="M3 13h18v-2H3v2zm0 4h18v-2H3v2zm0 4h18v-2H3v2zm0-8h18V9H3v2zm4-6v2h10V5H7z"/>',
      subscriptions: '<path d="M20 6h-4V4c0-1.11-.89-2-2-2h-4c-1.11 0-2 .89-2 2v2H4c-1.11 0-1.99.89-1.99 2L2 18c0 1.11.89 2 2 2h16c1.11 0 2-.89 2-2V8c0-1.11-.89-2-2-2zm-6 0h-4V4h4v2z"/>',
      source: '<path d="M2.5 19h19v2h-19zm16.49-3.21L10 11.25 5.24 6.49 4.83 6.9 10 12.07l8.66-8.66.41.42z"/>',
      settings: '<path d="M19.14 12.94c.04-.31.06-.63.06-.94 0-.31-.02-.63-.06-.94l2.03-1.58c.18-.14.23-.41.12-.61l-1.92-3.32c-.12-.22-.37-.29-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.6-.94l-.36-2.54c-.04-.24-.24-.41-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.57.24-1.1.56-1.6.94l-2.39-.96c-.22-.07-.47 0-.59.22L2.74 8.87c-.12.21-.07.47.12.61l2.03 1.58c-.04.31-.06.63-.06.94s.02.63.06.94l-2.03 1.58c-.18.14-.23.41-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.6.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.57-.24 1.1-.56 1.6-.94l2.39.96c.22.07.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6c-1.98 0-3.6-1.62-3.6-3.6s1.62-3.6 3.6-3.6 3.6 1.62 3.6 3.6-1.62 3.6-3.6 3.6z"/>',
      psychology: '<path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.42 0-8-3.58-8-8s3.58-8 8-8 8 3.58 8 8-3.58 8-8 8zm-1-13h2v6h-2zm0 8h2v2h-2z"/>'
    };
    const navEl = el('nav', { class: 'tube-nav' }, [
      el('ul', { class: 'tube-nav-list' }, items.map(i=>
        el('li', {}, [
          el('button', { class: 'tube-nav-btn', 'data-view': i.id, onclick: ()=> nav(i.id, {}) }, [
            el('svg', { class: 'tube-nav-icon', viewBox: '0 0 24 24', width: 24, height: 24 }, [
              el('path', { fill: 'currentColor', d: svg[i.icon] })
            ]),
            el('span', { class: 'tube-nav-label' }, [EntityTube.t(i.label)])
          ])
        ])
      ))
    ]);
    return navEl;
  }

  function buildShell(root){
    root.innerHTML = '';
    root.appendChild(el('div', { id: 'tube-root', class: 'tube-shell' }, [
      buildMasthead(),
      el('div', { class: 'tube-body' }, [
        buildNav(),
        el('main', { id: 'tube-main', class: 'tube-main' })
      ]),
      el('div', { id: 'tube-toasts', class: 'tube-toasts' })
    ]));

    document.getElementById('tube-search-in').addEventListener('keydown', e=>{
      if(e.key==='Enter'){ const q=e.target.value.trim(); if(q) nav('search', { q }); }
    });
    document.getElementById('tube-search-btn').addEventListener('click', ()=>{
      const q=document.getElementById('tube-search-in').value.trim(); if(q) nav('search', { q });
    });

    document.addEventListener('keydown', e=>{
      if(e.key==='/' && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && !e.target.isContentEditable){
        e.preventDefault(); document.getElementById('tube-search-in').focus();
      }
      if(e.key==='Escape'){
        document.getElementById('tube-lang-panel').classList.add('hidden');
      }
    });

    document.documentElement.dir = ['ar','he','fa','ur'].includes(LANG.ui) ? 'rtl' : 'ltr';
    if(window.EntityTube.ux) window.EntityTube.ux.mount(document.getElementById('tube-root'));
    window.addEventListener('hashchange', router);
    router();
  }

  async function healthCheck(){
    try{ await api('/health'); return true; }catch{ return false; }
  }

  function play(item, opts={}){
    const body = { id: item.id, fullscreen: !!opts.fullscreen };
    api('/vlc/play', { method: 'POST', body: JSON.stringify(body) }).catch(e=> toast(EntityTube.t('common.error')+': '+e.message, 'error'));
    api('/event', { method: 'POST', body: JSON.stringify({ type: 'open', video: item }) }).catch(()=>{});
    if(opts.fullscreen) api('/event', { method: 'POST', body: JSON.stringify({ type: 'play' }) }).catch(()=>{});
  }

  async function init(root){
    initLang();
    const ok = await healthCheck();
    if(!ok){
      root.innerHTML = '';
      root.appendChild(errorPanel(EntityTube.t('common.error')));
      return;
    }
    buildShell(root);
  }

  window.EntityTube = {
    apiBase: API_BASE,
    api, t: (k,v)=>{ const dict=window.TUBE_I18N?.[LANG.ui]||window.TUBE_I18N?.en||{}; let s=dict[k]||k; if(v) Object.entries(v).forEach(([kk,vv])=> s=s.replace('{'+kk+'}',vv)); return s; },
    views, nav, state: {}, card, play, toast, el, skeleton, skeletons, init
  };
})();