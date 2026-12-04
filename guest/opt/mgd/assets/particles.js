(() => {
  "use strict";

  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const limit = 60;
  const red = "#c81e28";
  const hot = "#ff2d37";
  let canvas, context, frame, lastTime, width, height, ratio;
  let particles = [];

  function ember(initial = false) {
    return {
      x: width * (.29 + Math.random() * .71),
      y: initial ? Math.random() * height : height + 8,
      size: .45 + Math.random() * 1.5,
      speed: 10 + Math.random() * 22,
      drift: (Math.random() - .5) * 13,
      phase: Math.random() * Math.PI * 2,
      bright: Math.random() < .15
    };
  }

  function clear() {
    if (context) context.clearRect(0, 0, width, height);
  }

  function resize() {
    const bounds = canvas.getBoundingClientRect();
    width = bounds.width;
    height = bounds.height;
    ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.round(width * ratio));
    canvas.height = Math.max(1, Math.round(height * ratio));
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    const count = Math.min(limit, Math.round(width * height / 10500));
    particles = Array.from({ length: count }, () => ember(true));
  }

  function draw(now) {
    const seconds = lastTime === undefined ? 0 : Math.min((now - lastTime) / 1000, .05);
    lastTime = now;
    clear();
    for (let i = 0; i < particles.length; i++) {
      const particle = particles[i];
      particle.x += (particle.drift + Math.sin(particle.phase + now / 1600) * 6) * seconds;
      particle.y -= particle.speed * seconds;
      if (particle.y < -8 || particle.x < -8 || particle.x > width + 8) {
        particles[i] = ember();
        continue;
      }
      const fade = Math.max(0, Math.min(1, particle.y / 34, (height - particle.y) / 32));
      context.globalAlpha = fade * (particle.bright ? .8 : .48);
      context.fillStyle = particle.bright ? hot : red;
      if (particle.bright) {
        context.globalAlpha *= .28;
        context.beginPath();
        context.arc(particle.x, particle.y, particle.size * 2.8, 0, Math.PI * 2);
        context.fill();
        context.globalAlpha = fade * .8;
      }
      context.beginPath();
      context.arc(particle.x, particle.y, particle.size, 0, Math.PI * 2);
      context.fill();
    }
    context.globalAlpha = 1;
    frame = requestAnimationFrame(draw);
  }

  function sync() {
    if (!canvas) return;
    if (motion.matches || document.hidden) {
      if (frame !== undefined) cancelAnimationFrame(frame);
      frame = lastTime = undefined;
      clear();
    } else if (frame === undefined) {
      frame = requestAnimationFrame(draw);
    }
  }

  let observer;
  function stop() {
    if (!canvas) return;
    if (frame !== undefined) cancelAnimationFrame(frame);
    document.removeEventListener("visibilitychange", sync);
    motion.removeEventListener("change", sync);
    window.removeEventListener("resize", resize);
    observer?.disconnect();
    clear();
    canvas = context = frame = lastTime = observer = undefined;
    particles = [];
  }

  function start(target) {
    stop();
    if (!(target instanceof HTMLCanvasElement)) return;
    context = target.getContext("2d");
    if (!context) return;
    canvas = target;
    resize();
    if (typeof ResizeObserver === "function") {
      observer = new ResizeObserver(() => {
        if (canvas) resize();
      });
      observer.observe(canvas);
    }
    window.addEventListener("resize", resize);
    motion.addEventListener("change", sync);
    document.addEventListener("visibilitychange", sync);
    sync();
  }

  window.MGParticles = { start, stop };
})();
