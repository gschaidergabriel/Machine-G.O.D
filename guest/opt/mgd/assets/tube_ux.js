(function(){
  'use strict';
  // EntityTube UX layer: prefs, sidebar, density, shortcuts, mini-player, scroll memory, view transitions.
  const ET = window.EntityTube;
  const el = ET.el;
  const DEF = { preview: true, glow: true, density: 'comfortable', nav: 'open', theater: false, mini: true };
  const DENS = ['compact', 'comfortable', 'large'];
  let data = Object.assign({}, DEF);
  try { Object.assign(data, JSON.parse(localStorage.getItem('tube:prefs') || '{}')); } catch(e) {}
  const prefs = {
    get: function(k){ return data[k]; },
    set: function(k, v){ data[k] = v; try { localStorage.setItem('tube:prefs', JSON.stringify(data)); } catch(e) {} }
  };
  const $ = function(id){ return document.getElementById(id); };
  const reduced = function(){ return !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches); };
  const tr = function(k, fb){ const v = ET.t(k); return v === k ? fb : v; };
  const ux = { fresh: false };
  let lastHash = location.hash, miniState = null, helpOpener = null;

  ux.apply = function(){
    const s = $('tube-root'); if(!s) return;
    s.classList.toggle('nav-collapsed', data.nav === 'collapsed');
    s.classList.toggle('tube-no-glow', !data.glow);
    DENS.forEach(function(d){ s.classList.toggle('density-' + d, data.density === d); });
    const b = s.querySelector('.tube-navtoggle');
    if(b) b.setAttribute('aria-expanded', String(data.nav !== 'collapsed'));
    const cur = location.hash.replace(/^#tube\/?/, '').split('/')[0] || 'home';
    s.querySelectorAll('.tube-nav-btn').forEach(function(n){ n.classList.toggle('active', n.getAttribute('data-view') === cur); });
    const w = s.querySelector('.tube-watch');
    if(w) w.classList.toggle('theater', !!data.theater);
  };
  ux.toggleNav = function(){ prefs.set('nav', data.nav === 'collapsed' ? 'open' : 'collapsed'); ux.apply(); };
  ux.cycleDensity = function(){
    prefs.set('density', DENS[(DENS.indexOf(data.density) + 1) % DENS.length]); ux.apply();
    ET.toast(tr('settings.density', 'Density') + ': ' + tr('settings.density.' + data.density, data.density));
  };

  // ---- view transition (wraps only the skeleton swap, never the network wait) ----
  ux.swap = function(fn){
    return new Promise(function(resolve){
      let ran = false;
      const run = function(){ if(ran) return; ran = true; try { fn(); } finally { resolve(); } };
      if(document.startViewTransition && !reduced() && !document.hidden){
        try {
          setTimeout(run, 150); // a stalled transition (hidden page) must never block navigation
          const vt = document.startViewTransition(run);
          ['ready', 'finished', 'updateCallbackDone'].forEach(function(k){ if(vt[k] && vt[k].catch) vt[k].catch(function(){}); });
          return;
        } catch(e) {}
      }
      run();
    });
  };

  // ---- scroll memory ----
  function scroller(){
    let n = $('tube-main');
    while(n && n !== document.documentElement){
      const o = getComputedStyle(n).overflowY;
      if((o === 'auto' || o === 'scroll') && n.scrollHeight > n.clientHeight) return n;
      n = n.parentElement;
    }
    return document.scrollingElement || document.documentElement;
  }
  function store(){ try { return JSON.parse(sessionStorage.getItem('tube:scroll') || '{}'); } catch(e) { return {}; } }
  ux.saveScroll = function(){
    const m = store(); m[lastHash] = scroller().scrollTop;
    try { sessionStorage.setItem('tube:scroll', JSON.stringify(m)); } catch(e) {}
  };
  ux.restoreScroll = function(fresh){
    const y = fresh ? 0 : (store()[location.hash] || 0);
    scroller().scrollTo({ top: y, behavior: 'auto' });
  };

  // ---- mini-player ----
  function closeMini(){
    const host = $('tube-mini');
    if(miniState){ try { miniState.vid.pause(); } catch(e) {} miniState.vid.remove(); miniState = null; }
    if(host){ host.replaceChildren(); host.hidden = true; }
  }
  function openMini(pl){
    closeMini();
    const host = $('tube-mini'); if(!host) return;
    host.setAttribute('role', 'region'); host.setAttribute('aria-label', pl.title || 'Mini-player');
    const vid = pl.vid;
    const bar = el('div', { class: 'tube-mini-bar' }, [
      el('span', { class: 'tube-mini-title' }, [pl.title || '']),
      el('button', { class: 'tube-btn tube-btn-sm', type: 'button',
        onclick: function(){ ET.nav('watch', { id: pl.id, t: Math.floor(vid.currentTime) }); } }, [tr('mini.expand', 'Expand')]),
      el('button', { class: 'tube-btn tube-btn-sm tube-btn-icon', type: 'button',
        'aria-label': tr('mini.close', 'Close'), onclick: closeMini }, ['×'])
    ]);
    vid.onended = closeMini;
    host.replaceChildren(vid, bar); host.hidden = false;
    miniState = { id: pl.id, vid: vid };
    ET.state.player = null;
  }
  ux.closeMini = closeMini;
  ux.takeMini = function(id){
    const t = miniState && miniState.id === id ? miniState.vid.currentTime : null;
    closeMini();
    return t;
  };
  ux.beforeRoute = function(view){
    ux.saveScroll(); lastHash = location.hash;
    const pl = ET.state.player;
    if(pl && pl.vid && view !== 'watch' && data.mini && !pl.vid.paused && !pl.vid.ended && document.contains(pl.vid)) openMini(pl);
  };

  // ---- cheat sheet ----
  function closeHelp(){
    const h = $('tube-help'); if(!h) return;
    h.remove(); if(helpOpener && helpOpener.focus) helpOpener.focus(); helpOpener = null;
  }
  function help(){
    if($('tube-help')){ closeHelp(); return; }
    helpOpener = document.activeElement;
    const rows = [
      ['/', 'shortcuts.search', 'Search'], ['j / k', 'shortcuts.move', 'Next / previous video'],
      ['Enter', 'shortcuts.open', 'Open video'], ['Space / k', 'shortcuts.play', 'Play / pause'],
      ['j / l · ← →', 'shortcuts.seek', 'Seek'], ['f', 'shortcuts.fullscreen', 'Fullscreen'],
      ['t', 'shortcuts.theater', 'Theater mode'], ['m', 'shortcuts.mute', 'Mute'],
      ['i', 'shortcuts.mini', 'Mini-player'], ['b', 'shortcuts.sidebar', 'Sidebar'], ['?', 'shortcuts.help', 'This help']
    ];
    const list = el('dl', { class: 'tube-kbd-list' }, rows.reduce(function(acc, r){
      acc.push(el('dt', {}, [el('kbd', {}, [r[0]])]), el('dd', {}, [tr(r[1], r[2])]));
      return acc;
    }, []));
    const close = el('button', { class: 'tube-close', type: 'button', 'aria-label': tr('mini.close', 'Close'), onclick: closeHelp }, ['×']);
    const panel = el('div', { id: 'tube-help', class: 'tube-panel tube-help', role: 'dialog', 'aria-modal': 'true',
      'aria-label': tr('shortcuts.title', 'Keyboard shortcuts') }, [
      close, el('div', { class: 'tube-help-box' }, [el('h2', { class: 'tube-section-title' }, [tr('shortcuts.title', 'Keyboard shortcuts')]), list])
    ]);
    panel.addEventListener('click', function(e){ if(e.target === panel) closeHelp(); });
    ($('tube-root') || document.body).append(panel);
    close.focus();
  }

  // ---- shortcuts ----
  function typing(t){ return !!t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable); }
  function view(){ return location.hash.replace(/^#tube\/?/, '').split('/')[0] || 'home'; }
  function moveCard(d){
    const cards = Array.prototype.slice.call($('tube-main').querySelectorAll('.tube-card[data-id], .tube-list-row[data-id]'));
    if(!cards.length) return;
    let i = cards.findIndex(function(c){ return c.contains(document.activeElement); });
    i = i < 0 ? (d > 0 ? 0 : cards.length - 1) : Math.max(0, Math.min(cards.length - 1, i + d));
    const c = cards[i];
    (c.querySelector('.tube-open') || c).focus({ preventScroll: true });
    c.scrollIntoView({ block: 'center', behavior: reduced() ? 'auto' : 'smooth' });
  }
  function watchKey(e){
    const pl = ET.state.player; if(!pl || !pl.vid) return false;
    const v = pl.vid, k = e.key, onVid = e.target === v, onBtn = e.target.tagName === 'BUTTON';
    const seek = function(d){ v.currentTime = Math.max(0, Math.min(v.duration || 1e9, v.currentTime + d)); };
    if((k === ' ' && !onVid && !onBtn) || k === 'k'){ if(v.paused) v.play().catch(function(){}); else v.pause(); }
    else if(k === 'j') seek(-10);
    else if(k === 'l') seek(10);
    else if(k === 'ArrowLeft' && !onVid) seek(-5);
    else if(k === 'ArrowRight' && !onVid) seek(5);
    else if(k === 'f'){ if(document.fullscreenElement) document.exitFullscreen(); else if(v.requestFullscreen) v.requestFullscreen(); }
    else if(k === 'm') v.muted = !v.muted;
    else if(k === 't'){ prefs.set('theater', !data.theater); ux.apply(); }
    else if(k === 'i') ET.nav('home', {});
    else if(/^[0-9]$/.test(k) && v.duration) v.currentTime = v.duration * Number(k) / 10;
    else return false;
    e.preventDefault();
    return true;
  }
  function onKey(e){
    if(e.ctrlKey || e.metaKey || e.altKey) return;
    if(e.key === 'Escape'){ closeHelp(); return; }
    if(e.key === 'Tab' && $('tube-help')){ e.preventDefault(); $('tube-help').querySelector('.tube-close').focus(); return; }
    if(typing(e.target)) return;
    if(e.key === '?'){ e.preventDefault(); help(); return; }
    if(e.key === 'b'){ ux.toggleNav(); return; }
    if(view() === 'watch' && watchKey(e)) return;
    if(e.key === 'j' || e.key === 'k'){ e.preventDefault(); moveCard(e.key === 'j' ? 1 : -1); }
  }

  ux.mount = function(shell){
    shell.append(el('div', { id: 'tube-mini', class: 'tube-mini', hidden: '' }));
    ux.apply();
    if(window.EntityTubePreview) window.EntityTubePreview.wire($('tube-main'), { pref: function(){ return data.preview; }, base: ET.apiBase });
    document.addEventListener('keydown', onKey);
    // the MGD GUI hides this iframe when another tab is opened: stop playback then
    window.addEventListener('message', function(e){
      if(e.data !== 'mgd-tube-pause') return;
      const pl = ET.state.player; if(pl && pl.vid) pl.vid.pause();
      closeMini();
      document.querySelectorAll('video').forEach(function(v){ v.pause(); });
    });
  };

  ET.prefs = prefs;
  ET.ux = ux;
})();
