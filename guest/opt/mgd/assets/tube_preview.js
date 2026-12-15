(function(){
  'use strict';

  const SEL = {
    thumb: '.tube-thumb, .tube-list-thumb, .tube-related-thumb',
    card: '.tube-card'
  };

  const DELAY = 350;
  const MAX_CAP = 12000;
  const SEEK_START_RATIO = 0.25;
  const MIN_DURATION_FOR_SEEK = 20;
  const PREVIEW_SEGMENT = 5000;
  const PLAYING_TIMEOUT = 3000;

  function createController(opts){
    opts = opts || {};
    const delay = typeof opts.delay === 'number' ? opts.delay : DELAY;
    const max = typeof opts.max === 'number' ? opts.max : MAX_CAP;
    const setTimeoutFn = opts.setTimeout || setTimeout;
    const clearTimeoutFn = opts.clearTimeout || clearTimeout;
    const enabled = typeof opts.enabled === 'function' ? opts.enabled : () => true;
    const startFn = typeof opts.start === 'function' ? opts.start : (card) => card && card.dataset?.id;

    let pendingTimer = null;
    let pendingCard = null;
    let activeTimer = null;
    let activeCard = null;
    let activeStartTime = 0;
    let activeHandle = null;

    function clearPending(){
      if (pendingTimer){
        clearTimeoutFn(pendingTimer);
        pendingTimer = null;
        pendingCard = null;
      }
    }

    function clearActive(){
      if (activeTimer){
        clearTimeoutFn(activeTimer);
        activeTimer = null;
      }
      activeCard = null;
      activeStartTime = 0;
      activeHandle = null;
    }

    function stopActive(){
      if (activeHandle && typeof activeHandle.stop === 'function'){
        activeHandle.stop();
      }
      clearActive();
    }

    function enter(card){
      if (!enabled() || !card || !card.matches(SEL.card)) return;
      if (card === pendingCard) return;
      if (card === activeCard) return;
      stopActive();
      clearPending();
      pendingCard = card;
      pendingTimer = setTimeoutFn(function(){
        pendingTimer = null;
        pendingCard = null;
        const id = startFn(card);
        if (id){
          activeCard = card;
          activeStartTime = Date.now();
          activeHandle = { stop: function(){ /* external stop */ } };
          activeTimer = setTimeoutFn(stopActive, max);
        }
      }, delay);
    }

    function leave(card, relatedTarget){
      if (!card || card !== activeCard && card !== pendingCard) return;
      if (relatedTarget && card.contains(relatedTarget)) return;
      if (card === pendingCard){
        clearPending();
      }else if (card === activeCard){
        stopActive();
      }
    }

    function getActive(){
      return activeCard;
    }

    function getPending(){
      return pendingCard;
    }

    return {
      enter: enter,
      leave: leave,
      get active(){ return getActive(); },
      get pending(){ return getPending(); },
      stopActive: stopActive
    };
  }

  function allowed(opts){
    opts = opts || {};
    if (opts.pref === false) return false;
    if (opts.reduced) return false;
    if (opts.finePointer === false) return false;
    if (opts.saveData) return false;
    if (opts.hidden) return false;
    return true;
  }

  function createVideoElement(){
    const v = document.createElement('video');
    v.className = 'tube-preview';
    v.muted = true;
    v.playsInline = true;
    v.preload = 'metadata';
    v.setAttribute('aria-hidden', 'true');
    return v;
  }

  function wire(scope, cfg){
    if (!scope) return;
    const prefFn = typeof cfg.pref === 'function' ? cfg.pref : () => true;
    const base = cfg.base || (location.protocol + '//' + location.hostname + ':8872');

    const controller = createController({
      start: function(card){ return card && card.dataset?.id; },
      enabled: function(){
        return prefFn() &&
               !window.matchMedia('(prefers-reduced-motion: reduce)').matches &&
               window.matchMedia('(hover: hover) and (pointer: fine)').matches &&
               !document.hidden;
      }
    });

    let video = null;
    let currentCard = null;
    let playingTimer = null;
    let rafId = null;
    let segmentStart = 0;
    let segmentEnd = 0;

    function ensureVideo(){
      if (!video){
        video = createVideoElement();
        video.addEventListener('loadedmetadata', onLoadedMetadata);
        video.addEventListener('playing', onPlaying);
        video.addEventListener('error', onError);
        video.addEventListener('stalled', onError);
        video.addEventListener('waiting', onWaiting);
      }
      return video;
    }

    function onLoadedMetadata(){
      if (!currentCard) return;
      const dur = video.duration;
      const seekTo = (dur >= MIN_DURATION_FOR_SEEK) ? dur * SEEK_START_RATIO : 0;
      segmentStart = seekTo;
      segmentEnd = seekTo + PREVIEW_SEGMENT / 1000;
      if (segmentEnd > dur) segmentEnd = dur;
      video.currentTime = seekTo;
      currentCard.classList.add('is-loading');
    }

    function onPlaying(){
      if (!currentCard) return;
      currentCard.classList.remove('is-loading');
      currentCard.classList.add('is-previewing');
      if (playingTimer){
        clearTimeout(playingTimer);
        playingTimer = null;
      }
      startProgressLoop();
    }

    function onError(){
      if (!currentCard) return;
      cleanupVideo();
      currentCard.classList.remove('is-loading', 'is-previewing');
      currentCard.classList.add('is-zoom');
    }

    function onWaiting(){
      if (!currentCard) return;
      currentCard.classList.add('is-loading');
    }

    function startProgressLoop(){
      if (rafId) cancelAnimationFrame(rafId);
      function tick(){
        if (!currentCard || !video || video.paused || video.ended){
          stopProgressLoop();
          return;
        }
        const dur = video.duration;
        if (dur > 0){
          const p = (video.currentTime - segmentStart) / (segmentEnd - segmentStart);
          if (p >= 0 && p <= 1){
            currentCard.style.setProperty('--pv', p.toFixed(3));
          }else if (video.currentTime >= segmentEnd){
            video.currentTime = segmentStart;
          }
        }
        rafId = requestAnimationFrame(tick);
      }
      rafId = requestAnimationFrame(tick);
    }

    function stopProgressLoop(){
      if (rafId){
        cancelAnimationFrame(rafId);
        rafId = null;
      }
    }

    function cleanupVideo(){
      stopProgressLoop();
      if (playingTimer){
        clearTimeout(playingTimer);
        playingTimer = null;
      }
      if (video){
        video.pause();
        video.removeAttribute('src');
        video.load();
        if (video.parentNode) video.parentNode.removeChild(video);
      }
      if (currentCard){
        currentCard.classList.remove('is-loading', 'is-previewing', 'is-zoom');
        currentCard.style.removeProperty('--pv');
      }
      currentCard = null;
    }

    function stop(){
      controller.stopActive();
      cleanupVideo();
    }

    function onPointerMove(e){
      if (!allowed({ pref: prefFn(), reduced: window.matchMedia('(prefers-reduced-motion: reduce)').matches, finePointer: window.matchMedia('(pointer: fine)').matches, saveData: navigator.connection?.saveData, hidden: document.hidden })) return;
      const card = e.target.closest(SEL.card);
      if (card){
        controller.enter(card);
      }
    }

    function onPointerLeave(e){
      const card = e.target.closest(SEL.card);
      if (card){
        controller.leave(card, e.relatedTarget);
      }
    }

    function onPointerDown(){
      stop();
    }

    function onScroll(){
      stop();
    }

    function onBlur(){
      stop();
    }

    function onKeyDown(e){
      if (e.key === 'Escape'){
        stop();
      }
    }

    function onHashChange(){
      stop();
    }

    function onVisibilityChange(){
      if (document.hidden) stop();
    }

    scope.addEventListener('pointermove', onPointerMove, { passive: true });
    scope.addEventListener('pointerleave', onPointerLeave, { passive: true });
    scope.addEventListener('pointerdown', onPointerDown, { passive: true, capture: true });
    scope.addEventListener('scroll', onScroll, { passive: true, capture: true });
    window.addEventListener('blur', onBlur);
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('hashchange', onHashChange);
    document.addEventListener('visibilitychange', onVisibilityChange);

    const originalEnter = controller.enter;
    controller.enter = function(card){
      originalEnter(card);
      if (controller.active === card && card !== currentCard){
        const id = card.dataset.id;
        if (id){
          const v = ensureVideo();
          const thumb = card.querySelector(SEL.thumb);
          if (thumb){
            thumb.appendChild(v);
            currentCard = card;
            v.src = base + '/tube/stream?id=' + encodeURIComponent(id);
            playingTimer = setTimeout(function(){
              if (currentCard === card && !currentCard.classList.contains('is-previewing')){
                onError();
              }
            }, PLAYING_TIMEOUT);
          }
        }
      }
    };

    const originalLeave = controller.leave;
    controller.leave = function(card, relatedTarget){
      originalLeave(card, relatedTarget);
      if (card === currentCard && (!relatedTarget || !card.contains(relatedTarget))){
        cleanupVideo();
      }
    };

    return { stop: stop };
  }

  const EntityTubePreview = {
    SEL: SEL,
    DELAY: DELAY,
    createController: createController,
    allowed: allowed,
    wire: wire
  };

  if (typeof module !== 'undefined' && module.exports){
    module.exports = EntityTubePreview;
  }
  if (typeof window !== 'undefined'){
    window.EntityTubePreview = EntityTubePreview;
  }
})();