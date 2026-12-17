(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.MGDFace = factory();
  }
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const VISEMES = ['rest', 'closed', 'open', 'wide', 'round', 'teeth', 'tongue', 'smile'];

  const SHAPES = {
    rest: { open: 0.05, wide: 0, round: 0, teeth: false, tongue: false },
    closed: { open: 0, wide: 0, round: 0, teeth: false, tongue: false },
    open: { open: 0.8, wide: 0.3, round: 0.2, teeth: false, tongue: false },
    wide: { open: 0.7, wide: 0.8, round: 0.1, teeth: false, tongue: false },
    round: { open: 0.6, wide: 0.2, round: 0.8, teeth: false, tongue: false },
    teeth: { open: 0.4, wide: 0.4, round: 0, teeth: true, tongue: false },
    tongue: { open: 0.5, wide: 0.3, round: 0.2, teeth: false, tongue: true },
    smile: { open: 0.3, wide: 0.7, round: 0.1, teeth: false, tongue: false }
  };

  function mouthShape(name) {
    return SHAPES[name] || SHAPES.rest;
  }

  function eyeOffset(tx, ty, max) {
    const x = Math.max(-max, Math.min(max, tx * max));
    const y = Math.max(-max, Math.min(max, ty * max));
    return { x, y };
  }

  function ease(cur, target, dt_ms, tau_ms = 120) {
    if (dt_ms <= 0) return target;
    const alpha = 1 - Math.exp(-dt_ms / tau_ms);
    return cur + (target - cur) * alpha;
  }

  function nextBlinkMs(rng) {
    const r = rng();
    return 2000 + Math.floor(r * 5001);
  }

  const reducedMotionQuery = typeof window !== 'undefined' && window.matchMedia
    ? window.matchMedia('(prefers-reduced-motion: reduce)')
    : { matches: false, addEventListener: () => {}, removeEventListener: () => {} };

  function createFace(host, opts) {
    opts = opts || {};
    const maxEyeOffset = opts.maxEyeOffset || 3;
    const faceColor = opts.faceColor || '#1a1a1a';
    const skinColor = opts.skinColor || '#9a8470';     // neutral muted tan (not green; the owner's wish about green skin is open)
    const skinShade = opts.skinShade || '#6e5d4c';
    const shirtColor = opts.shirtColor || '#2b2b2b';   // Machine God dark gray
    const hairColor = opts.hairColor || '#ff3b0a';     // fire red
    const hairFlame = opts.hairFlame || '#ff7a1a';
    const hatColor = opts.hatColor || '#2e8b2e';       // green hat
    const hatBand = opts.hatBand || '#1b5e1b';
    const accentColor = opts.accentColor || '#8b0000';
    const accentColorBright = opts.accentColorBright || '#c1121f';

    let reducedMotion = reducedMotionQuery.matches;
    let speaking = false;
    let currentViseme = 'rest';
    let gazeX = 0, gazeY = 0;
    let targetGazeX = 0, targetGazeY = 0;
    let blinkTimer = null;
    let animationFrame = null;
    let lastTime = 0;

    const svgNS = 'http://www.w3.org/2000/svg';

    function createSVGElement(tag, attrs) {
      const el = document.createElementNS(svgNS, tag);
      Object.keys(attrs).forEach(k => el.setAttribute(k, attrs[k]));
      return el;
    }

    function scheduleBlink() {
      if (blinkTimer) clearTimeout(blinkTimer);
      if (reducedMotion) return;
      const delay = nextBlinkMs(Math.random);
      blinkTimer = setTimeout(() => {
        const lids = host.querySelectorAll('.mgd-lid');
        lids.forEach(lid => lid.classList.add('blink'));
        setTimeout(() => {
          lids.forEach(lid => lid.classList.remove('blink'));
          scheduleBlink();
        }, 150);
      }, delay);
    }

    function animate(time) {
      if (!lastTime) lastTime = time;
      const dt = time - lastTime;
      lastTime = time;

      if (!reducedMotion) {
        gazeX = ease(gazeX, targetGazeX, dt);
        gazeY = ease(gazeY, targetGazeY, dt);
      } else {
        gazeX = targetGazeX;
        gazeY = targetGazeY;
      }

      const pupils = host.querySelectorAll('.mgd-pupil');
      pupils.forEach(p => {
        p.setAttribute('cx', gazeX);
        p.setAttribute('cy', gazeY);
      });

      animationFrame = requestAnimationFrame(animate);
    }

    function buildFace() {
      host.classList.add('mgd-face');
      host.innerHTML = '';

      const svg = createSVGElement('svg', {
        width: '100%',
        height: '100%',
        viewBox: '-62 -72 124 152',
        preserveAspectRatio: 'xMidYMid meet'
      });

      // Male, Hulk-like figure: broad chest and shoulders, thick neck, heavy brow, square jaw, fire-red hair, green hat.
      const fig = createSVGElement('g', { class: 'mgd-figure' });
      const add = (tag, a) => { fig.appendChild(createSVGElement(tag, a)); };
      const ink = { stroke: '#0d0d0d', 'stroke-width': '1.5', 'stroke-linejoin': 'round' };
      const mk = (d, fill, cls) => add('path', Object.assign({ d: d, fill: fill, class: cls || 'mgd-fig' }, ink));
      mk('M -58 78 Q -60 40 -30 34 L 30 34 Q 60 40 58 78 Z', shirtColor, 'mgd-body');
      mk('M -18 20 L 18 20 L 24 40 L -24 40 Z', skinShade, 'mgd-neck');
      mk('M -34 -24 L 34 -24 L 38 12 Q 36 38 0 38 Q -36 38 -38 12 Z', skinColor, 'mgd-face-shape');
      mk('M -36 -22 Q 0 -34 36 -22 L 36 -14 Q 0 -24 -36 -14 Z', skinShade, 'mgd-brow');
      mk('M -34 -30 L -46 -18 L -39 -17 L -45 -2 L -37 -5 L -41 12 L -34 4 Z', hairColor, 'mgd-hair');
      mk('M 34 -30 L 46 -18 L 39 -17 L 45 -2 L 37 -5 L 41 12 L 34 4 Z', hairColor, 'mgd-hair');
      mk('M -30 -30 L -24 -22 L -16 -30 L -8 -22 L 0 -31 L 8 -22 L 16 -30 L 24 -22 L 30 -30 Z', hairFlame, 'mgd-hair');
      mk('M -26 -32 L -22 -60 Q 0 -68 22 -60 L 26 -32 Z', hatColor, 'mgd-hat');
      mk('M -25 -42 L 25 -42 L 25.5 -36 L -25.5 -36 Z', hatBand, 'mgd-hat-band');
      add('ellipse', Object.assign({ cx: '0', cy: '-31', rx: '54', ry: '8', fill: hatColor, class: 'mgd-hat' }, ink));
      svg.appendChild(fig);

      const leftEyeGroup = createSVGElement('g', { class: 'mgd-eye', transform: 'translate(-16, -8)' });
      const leftEyeWhite = createSVGElement('ellipse', {
        cx: '0', cy: '0', rx: '7.5', ry: '4.2',
        fill: '#1a1a1a', stroke: accentColor, 'stroke-width': '1.5'
      });
      const leftPupil = createSVGElement('circle', {
        cx: '0', cy: '0', r: '2.6',
        fill: accentColorBright, class: 'mgd-pupil'
      });
      const leftLid = createSVGElement('path', {
        d: 'M -9 0 Q 0 -6 9 0',
        fill: 'none', stroke: skinShade, 'stroke-width': '5',
        'stroke-linecap': 'round', class: 'mgd-lid', 'transform': 'translate(0, -3.5)'
      });
      leftEyeGroup.append(leftEyeWhite, leftPupil, leftLid);

      const rightEyeGroup = createSVGElement('g', { class: 'mgd-eye', transform: 'translate(16, -8)' });
      const rightEyeWhite = createSVGElement('ellipse', {
        cx: '0', cy: '0', rx: '7.5', ry: '4.2',
        fill: '#1a1a1a', stroke: accentColor, 'stroke-width': '1.5'
      });
      const rightPupil = createSVGElement('circle', {
        cx: '0', cy: '0', r: '2.6',
        fill: accentColorBright, class: 'mgd-pupil'
      });
      const rightLid = createSVGElement('path', {
        d: 'M -9 0 Q 0 -6 9 0',
        fill: 'none', stroke: skinShade, 'stroke-width': '5',
        'stroke-linecap': 'round', class: 'mgd-lid', 'transform': 'translate(0, -3.5)'
      });
      rightEyeGroup.append(rightEyeWhite, rightPupil, rightLid);

      const mouthGroup = createSVGElement('g', { class: 'mgd-mouth', transform: 'translate(0, 22)' });
      const mouthPath = createSVGElement('path', {
        d: 'M -17 0 Q 0 3 17 0',
        fill: 'none', stroke: accentColor, 'stroke-width': '3',
        'stroke-linecap': 'round', class: 'mgd-mouth-path'
      });
      const teethGroup = createSVGElement('g', { class: 'mgd-teeth', transform: 'translate(-15, -2)' });
      for (let i = 0; i < 6; i++) {
        const tooth = createSVGElement('rect', {
          x: i * 5, y: '0', width: '4', height: '8',
          fill: '#3a0000', rx: '1'
        });
        teethGroup.appendChild(tooth);
      }
      const tongue = createSVGElement('ellipse', {
        cx: '0', cy: '6', rx: '10', ry: '6',
        fill: accentColorBright, class: 'mgd-tongue', style: 'display:none'
      });
      mouthGroup.append(mouthPath, teethGroup, tongue);

      svg.append(leftEyeGroup, rightEyeGroup, mouthGroup);
      host.appendChild(svg);

      setViseme('rest');   // hide teeth/tongue until the first real viseme
      scheduleBlink();
      animate(0);
    }

    function setViseme(name) {
      currentViseme = VISEMES.includes(name) ? name : 'rest';
      const shape = mouthShape(currentViseme);
      const mouthPath = host.querySelector('.mgd-mouth-path');
      const teethGroup = host.querySelector('.mgd-teeth');
      const tongueEl = host.querySelector('.mgd-tongue');

      if (!mouthPath) return;

      const open = shape.open;
      const wide = shape.wide;
      const round = shape.round;

      const w = 17 * (1 - wide * 0.15) * (1 - round * 0.35);
      const h = open * 20;
      const d = open < 0.1 ? `M ${-w} 0 Q 0 3 ${w} 0`
        : `M ${-w} 0 Q 0 ${-h * 0.15} ${w} 0 Q 0 ${h * 1.4} ${-w} 0 Z`;
      mouthPath.setAttribute('fill', open < 0.1 ? 'none' : '#2a0000');
      mouthPath.setAttribute('d', d);

      if (teethGroup) {
        teethGroup.style.display = shape.teeth ? 'block' : 'none';
      }
      if (tongueEl) {
        tongueEl.style.display = shape.tongue ? 'block' : 'none';
      }
    }

    function lookAt(x, y) {
      targetGazeX = Math.max(-1, Math.min(1, x)) * maxEyeOffset;
      targetGazeY = Math.max(-1, Math.min(1, y)) * maxEyeOffset;
    }

    function setReducedMotion(bool) {
      reducedMotion = bool;
      if (!reducedMotion) {
        scheduleBlink();
      } else if (blinkTimer) {
        clearTimeout(blinkTimer);
        blinkTimer = null;
        host.querySelectorAll('.mgd-lid').forEach(l => l.classList.remove('blink'));
      }
    }

    function setExpression(name) {
      const lids = host.querySelectorAll('.mgd-lid');
      const eyeWhites = host.querySelectorAll('.mgd-eye ellipse:first-child');
      switch (name) {
        case 'tired':
          lids.forEach(l => l.setAttribute('transform', 'translate(0, -1.2)'));
          eyeWhites.forEach(e => e.setAttribute('ry', '4.2'));
          break;
        case 'alert':
          lids.forEach(l => l.setAttribute('transform', 'translate(0, -5.5)'));
          eyeWhites.forEach(e => e.setAttribute('ry', '5.6'));
          break;
        case 'calm':
          lids.forEach(l => l.setAttribute('transform', 'translate(0, -2.4)'));
          eyeWhites.forEach(e => e.setAttribute('ry', '4.2'));
          break;
        case 'neutral':
        default:
          lids.forEach(l => l.setAttribute('transform', 'translate(0, -3.5)'));
          eyeWhites.forEach(e => e.setAttribute('ry', '4.2'));
      }
    }

    function setSpeaking(bool) {
      speaking = bool;
    }

    function destroy() {
      if (blinkTimer) clearTimeout(blinkTimer);
      if (animationFrame) cancelAnimationFrame(animationFrame);
      host.innerHTML = '';
      host.classList.remove('mgd-face');
    }

    if (typeof document !== 'undefined') {
      buildFace();
      setViseme('rest');
      setExpression('neutral');
    }

    return {
      setViseme,
      lookAt,
      setReducedMotion,
      setExpression,
      setSpeaking,
      destroy
    };
  }

  return {
    VISEMES,
    mouthShape,
    eyeOffset,
    ease,
    nextBlinkMs,
    createFace
  };
});