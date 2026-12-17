(function(root){
  'use strict';
  // Hover preview for video cards. Never talks to the history/learning endpoints:
  // it only GETs the media stream (fallback is pure CSS), so hovering is not a view.
  const SEL = '.tube-card[data-id], .tube-list-row[data-id], .tube-related-row[data-id]';
  const THUMB = '.tube-thumb, .tube-list-thumb, .tube-related-thumb';
  const DELAY = 350, SEGMENT = 5, MAX_MS = 12000, ZOOM_AFTER = 3000;

  // env: {pref, reduced, finePointer, saveData, hidden}
  function allowed(env){
    return !!env.pref && !env.reduced && !!env.finePointer && !env.saveData && !env.hidden;
  }

  // Pure timing/lifecycle logic: one pending timer, one active preview, instant stop.
  function createController(o){
    const delay = o.delay == null ? DELAY : o.delay;
    const max = o.max == null ? MAX_MS : o.max;
    const setT = o.setTimeout || setTimeout, clrT = o.clearTimeout || clearTimeout;
    let timer = null, capTimer = null, pending = null, active = null;

    function stop(){
      if(timer != null){ clrT(timer); timer = null; }
      if(capTimer != null){ clrT(capTimer); capTimer = null; }
      pending = null;
      if(active){ const a = active; active = null; a.handle.stop(); }
    }
    function enter(card){
      if(card === pending || (active && active.card === card)) return;
      stop();
      if(!o.enabled()) return;
      pending = card;
      timer = setT(function(){
        timer = null; pending = null;
        if(!o.enabled()) return;
        const handle = o.start(card);
        if(!handle) return;
        active = { card: card, handle: handle };
        capTimer = setT(function(){ capTimer = null; if(active && active.card === card) stop(); }, max);
      }, delay);
    }
    function leave(card, to){
      if(to && card && card.contains && card.contains(to)) return;
      stop();
    }
    return {
      enter: enter, leave: leave, stop: stop,
      get active(){ return active ? active.card : null; },
      get pending(){ return pending; }
    };
  }

  const api = { SEL: SEL, DELAY: DELAY, SEGMENT: SEGMENT, MAX_MS: MAX_MS, allowed: allowed, createController: createController };
  if(typeof module === 'object' && module.exports) module.exports = api;
  if(typeof window === 'undefined') return;

  // ---- DOM wiring (browser only) ----
  let shared = null;
  function video(){
    if(shared) return shared;
    shared = document.createElement('video');
    shared.className = 'tube-preview';
    shared.muted = true; shared.loop = false; shared.playsInline = true;
    shared.preload = 'metadata'; shared.tabIndex = -1;
    shared.setAttribute('aria-hidden', 'true'); shared.setAttribute('disablepictureinpicture', '');
    return shared;
  }

  function startDom(card, base){
    const thumb = card.querySelector(THUMB);
    const id = card.getAttribute('data-id');
    if(!thumb || !id) return null;
    const v = video();
    let from = 0, raf = 0, dead = false;
    card.classList.add('is-loading');
    const zoomT = setTimeout(function(){
      if(!dead && !card.classList.contains('is-previewing')) card.classList.add('is-zoom');
    }, ZOOM_AFTER);

    function tick(){
      if(dead) return;
      const p = Math.max(0, Math.min(1, (v.currentTime - from) / SEGMENT));
      card.style.setProperty('--pv', p.toFixed(3));
      if(v.currentTime - from >= SEGMENT) v.currentTime = from;
      raf = requestAnimationFrame(tick);
    }
    v.onloadedmetadata = function(){
      const d = v.duration;
      from = isFinite(d) && d >= 20 ? d * 0.25 : 0;
      try { v.currentTime = from; } catch(e){}
      const pr = v.play();
      if(pr && pr.catch) pr.catch(function(){ if(!dead) card.classList.add('is-zoom'); });
    };
    v.onplaying = function(){
      if(dead) return;
      card.classList.remove('is-loading', 'is-zoom');
      card.classList.add('is-previewing');
      cancelAnimationFrame(raf); raf = requestAnimationFrame(tick);
    };
    v.onerror = function(){ if(!dead){ card.classList.remove('is-loading'); card.classList.add('is-zoom'); } };
    thumb.append(v);
    v.src = base + '/tube/stream?id=' + encodeURIComponent(id);
    return {
      stop: function(){
        dead = true; clearTimeout(zoomT); cancelAnimationFrame(raf);
        v.onloadedmetadata = v.onplaying = v.onerror = null;
        v.pause(); v.removeAttribute('src'); v.load(); v.remove();
        card.classList.remove('is-loading', 'is-previewing', 'is-zoom');
        card.style.removeProperty('--pv');
      }
    };
  }

  // deps: {pref(): bool, base: string}
  function wire(scope, deps){
    const mq = function(q){ return !!(window.matchMedia && window.matchMedia(q).matches); };
    const env = function(){
      const c = navigator.connection;
      return { pref: deps.pref(), reduced: mq('(prefers-reduced-motion: reduce)'),
        finePointer: mq('(hover: hover) and (pointer: fine)'), saveData: !!(c && c.saveData), hidden: document.hidden };
    };
    const ctl = createController({
      enabled: function(){ return allowed(env()); },
      start: function(card){ return startDom(card, deps.base); }
    });
    // pointermove (not pointerover): content scrolling under a still cursor must not start a preview.
    scope.addEventListener('pointermove', function(e){
      if(e.pointerType && e.pointerType !== 'mouse' && e.pointerType !== 'pen') return;
      const card = e.target.closest && e.target.closest(SEL);
      if(card) ctl.enter(card); else ctl.stop();
    }, { passive: true });
    scope.addEventListener('pointerout', function(e){
      const card = e.target.closest && e.target.closest(SEL);
      if(card) ctl.leave(card, e.relatedTarget);
    }, { passive: true });
    scope.addEventListener('pointerdown', ctl.stop, { passive: true });
    window.addEventListener('scroll', ctl.stop, { passive: true, capture: true });
    window.addEventListener('blur', ctl.stop);
    window.addEventListener('keydown', function(e){ if(e.key === 'Escape') ctl.stop(); });
    document.addEventListener('visibilitychange', function(){ if(document.hidden) ctl.stop(); });
    window.addEventListener('hashchange', ctl.stop);
    return ctl;
  }

  api.wire = wire;
  window.EntityTubePreview = api;
})(typeof window !== 'undefined' ? window : globalThis);
