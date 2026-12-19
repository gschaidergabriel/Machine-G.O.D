(function(root) {
  'use strict';

  var api = {
    glance: glance,
    mount: mount
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }

  root.MGAvatar = api;

  function glance(rnd) {
    rnd = rnd || Math.random;
    return [(rnd() * 2 - 1) * 0.8, (rnd() * 2 - 1) * 0.35];
  }

  var styleInjected = false;
  var face = null;
  var lookInterval = null;
  var outTimer = null;

  function injectStyle() {
    if (styleInjected) return;
    var css = '/*@@FACECSS@@*/' +
      '#mgdAv{position:fixed;right:26px;bottom:104px;width:230px;height:290px;z-index:60;pointer-events:none;display:none;border-radius:18px;}' +
      '#mgdAv.show,#mgdAv.out{display:block;}' +
      '#mgdAv .avbox{width:100%;height:100%;border-radius:18px;border:2px solid #ff3b0a;box-shadow:0 0 24px #ff3b0a, inset 0 0 24px rgba(255,59,10,0.3);background:radial-gradient(ellipse at center,rgba(30,10,5,0.95) 0%,rgba(10,2,1,0.98) 100%);overflow:hidden;transform-origin:center;}' +
      '#mgdAv .avgrid{position:absolute;top:0;left:0;width:100%;height:100%;background-image:linear-gradient(rgba(255,59,10,0.06) 1px,transparent 1px),linear-gradient(90deg,rgba(255,59,10,0.06) 1px,transparent 1px);background-size:12px 12px;pointer-events:none;}' +
      '#mgdAv .avface{position:absolute;top:48px;left:25px;width:180px;height:200px;}' +
      '#mgdAv .avscan{position:absolute;top:0;left:0;width:100%;height:4px;background:linear-gradient(90deg,transparent,#ff8c00,#ff3b00,#ff8c00,transparent);opacity:0;pointer-events:none;}' +
      '#mgdAv .avtag{position:absolute;bottom:10px;left:50%;transform:translateX(-50%);font-family:monospace;font-size:11px;color:#ff8c00;letter-spacing:1px;text-transform:uppercase;white-space:nowrap;}' +
      '#mgdAv .avtag::before{content:"";display:inline-block;width:6px;height:6px;border-radius:50%;background:#ff0000;margin-right:6px;animation:blink 1s infinite;vertical-align:middle;}' +
      '@keyframes blink{0%,50%{opacity:1}51%,100%{opacity:0}}' +
      '@keyframes materialiseBox{0%{transform:scale(.55,.04);filter:brightness(3)}60%{transform:scale(1.02,1.02);filter:brightness(1.2)}100%{transform:scale(1);filter:brightness(1)}}' +
      '@keyframes faceIn{0%{opacity:0;filter:blur(8px) hue-rotate(120deg);transform:translateX(-4px)}20%{transform:translateX(4px)}40%{transform:translateX(-2px)}60%{transform:translateX(2px)}100%{opacity:1;filter:blur(0) hue-rotate(0);transform:none}}' +
      '@keyframes scanSweep{0%{top:0;opacity:1}100%{top:100%;opacity:0}}' +
      '@keyframes powerDownBox{0%{transform:scale(1);filter:brightness(1)}30%{transform:scale(1.02,.06);filter:brightness(4)}100%{transform:scale(.55,0);filter:brightness(1);opacity:0}}' +
      '@keyframes faceOut{0%{opacity:1;filter:blur(0)}40%{opacity:.6;filter:blur(4px) hue-rotate(60deg)}100%{opacity:0;filter:blur(12px) hue-rotate(180deg)}}' +
      '#mgdAv.show .avbox{animation:materialiseBox .9s cubic-bezier(.22,1,.36,1) forwards;}' +
      '#mgdAv.show .avface{animation:faceIn .7s cubic-bezier(.22,1,.36,1) .1s both;}' +
      '#mgdAv.show .avscan{animation:scanSweep .9s ease-out .1s forwards;}' +
      '#mgdAv.out .avbox{animation:powerDownBox .6s cubic-bezier(.55,0,.68,.19) forwards;}' +
      '#mgdAv.out .avface{animation:faceOut .5s ease-in forwards;}' +
      '#mgdAv.out .avscan{display:none;}' +
      '@media (prefers-reduced-motion:reduce){#mgdAv .avbox,#mgdAv .avface,#mgdAv .avscan{animation:none!important;transition:opacity .3s!important}#mgdAv .avscan,#mgdAv .avtag::before{display:none!important}#mgdAv.show .avbox,#mgdAv.show .avface{opacity:1}#mgdAv.out .avbox,#mgdAv.out .avface{opacity:0}}' +
      '@media (max-width:900px){#mgdAv{right:12px;bottom:130px;width:150px;height:190px}#mgdAv .avface{width:110px;height:120px;left:20px;top:34px}}';

    var style = document.createElement('style');
    style.textContent = css;
    document.head.appendChild(style);
    styleInjected = true;
  }

  function ensureAvatar() {
    var el = document.getElementById('mgdAv');
    if (el) return el;
    injectStyle();
    el = document.createElement('div');
    el.id = 'mgdAv';
    el.setAttribute('aria-hidden', 'true');
    el.innerHTML =
      '<div class="avbox">' +
        '<div class="avgrid"></div>' +
        '<div class="avface"></div>' +
        '<div class="avscan"></div>' +
        '<div class="avtag">LIVE</div>' +
      '</div>';
    document.body.appendChild(el);
    return el;
  }

  function show() {
    var el = ensureAvatar();
    if (outTimer) {
      clearTimeout(outTimer);
      outTimer = null;
    }
    el.classList.remove('out');
    el.offsetWidth;
    el.classList.add('show');
    if (!face && root.MGDFace && root.MGDFace.createFace) {
      var faceEl = el.querySelector('.avface');
      if (faceEl) {
        face = root.MGDFace.createFace(faceEl, {});
      }
    }
    if (lookInterval) clearInterval(lookInterval);
    lookInterval = setInterval(function() {
      if (face && face.lookAt) {
        var g = glance();
        face.lookAt(g[0], g[1]);
      }
    }, 1800);
  }

  function hide() {
    var el = document.getElementById('mgdAv');
    if (!el || !el.classList.contains('show')) return;
    if (lookInterval) {
      clearInterval(lookInterval);
      lookInterval = null;
    }
    el.classList.remove('show');
    el.offsetWidth;
    el.classList.add('out');
    outTimer = setTimeout(function() {
      el.classList.remove('out');
      if (face && face.destroy) {
        face.destroy();
      }
      face = null;
      outTimer = null;
    }, 650);
  }

  function sync(btn) {
    var pressed = btn.getAttribute('aria-pressed') === 'true';
    if (pressed) show();
    else hide();
  }

  function mount(o) {
    var btn = o && o.btn;
    var doc = (o && o.doc) || document;
    if (!btn) return;
    sync(btn);
    if (root.MutationObserver) {
      var observer = new root.MutationObserver(function(mutations) {
        mutations.forEach(function(m) {
          if (m.type === 'attributes' && m.attributeName === 'aria-pressed') {
            sync(btn);
          }
        });
      });
      observer.observe(btn, { attributes: true, attributeFilter: ['aria-pressed'] });
    }
  }
})(typeof window !== 'undefined' ? window : this);