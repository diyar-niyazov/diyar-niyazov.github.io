// Living background grid: a faint dot at the centre of every character cell, behind the page.
// A click sends a carnelian ring through them at the same speed as the letter ripple (letter-ripple.ts).
import { SHOCK_RADIUS, SHOCK_SPEED } from './letter-utils';

const fine = matchMedia('(hover: hover) and (pointer: fine)');
const reduced = matchMedia('(prefers-reduced-motion: reduce)');

if (fine.matches && !reduced.matches) init();

type Wave = { x: number; y: number; t0: number; radius: number; speed: number; falloff: number };

function init() {
  const canvas = document.createElement('canvas');
  canvas.setAttribute('aria-hidden', 'true');
  canvas.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none';
  document.body.prepend(canvas);
  const ctx = canvas.getContext('2d')!;

  const css = getComputedStyle(document.documentElement);
  const rgb = (name: string) => {
    const hex = css.getPropertyValue(name).trim().replace('#', '');
    return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
  };
  const blend = (a: number[], b: number[], t: number) =>
    `rgb(${a.map((v, i) => Math.round(b[i] + (v - b[i]) * t)).join(',')})`;
  const BG = rgb('--bg');
  const IDLE = blend(rgb('--fg'), BG, 0.14);
  const LEVELS = 8;
  const LIT = Array.from({ length: LEVELS }, (_, i) => blend(rgb('--carnelian'), BG, (i + 1) / LEVELS));

  const probe = document.createElement('span');
  probe.style.cssText = 'position:absolute;visibility:hidden;width:1ch;height:var(--lh)';
  document.body.append(probe);

  const SUB = 3; // dots per cell, per axis
  const BAND = 56; // px thickness of the lit ring
  const R = 0.6; // idle dot radius, px

  let cw = 8, ch = 24, ox = 0, w = 0, h = 0, dpr = 1;
  let tile: CanvasPattern | null = null;
  const measure = () => {
    const r = probe.getBoundingClientRect();
    cw = r.width || 8;
    ch = r.height || 24;
    ox = parseFloat(getComputedStyle(document.body).paddingLeft) % cw;
    dpr = devicePixelRatio || 1;
    w = innerWidth;
    h = innerHeight;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);

    // The idle dots are one cell's worth, drawn once and repeated by the browser.
    const tw = Math.max(1, Math.round(cw * dpr));
    const th = Math.max(1, Math.round(ch * dpr));
    const t = document.createElement('canvas');
    t.width = tw;
    t.height = th;
    const tc = t.getContext('2d')!;
    tc.fillStyle = IDLE;
    tc.beginPath();
    for (let i = 0; i < SUB; i++) {
      for (let j = 0; j < SUB; j++) {
        const x = ((i + 0.5) / SUB) * tw;
        const y = ((j + 0.5) / SUB) * th;
        tc.moveTo(x + R * dpr, y);
        tc.arc(x, y, R * dpr, 0, Math.PI * 2);
      }
    }
    tc.fill();
    tile = ctx.createPattern(t, 'repeat')!;
    tile.setTransform(new DOMMatrix().scale((cw * dpr) / tw, (ch * dpr) / th));
    draw(performance.now());
  };

  const waves: Wave[] = [];
  let raf = 0;

  function draw(now: number) {
    raf = 0;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    // Idle dots: one repeated pattern, shifted so they stay on the text lines as the page scrolls.
    const yOff = -(scrollY % ch);
    ctx.setTransform(1, 0, 0, 1, ox * dpr, yOff * dpr);
    ctx.fillStyle = tile!;
    ctx.fillRect(-cw * dpr, -ch * dpr, canvas.width + 2 * cw * dpr, canvas.height + 2 * ch * dpr);

    for (let i = waves.length - 1; i >= 0; i--) {
      const wv = waves[i];
      if ((now - wv.t0) * wv.speed > (isFinite(wv.radius) ? wv.radius : Math.hypot(w, h)) + 60) waves.splice(i, 1);
    }

    // Lit dots: only those inside each ring's band are visited, grouped by brightness into one path each.
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const sx = cw / SUB;
    const sy = ch / SUB;
    const paths = Array.from({ length: LEVELS }, () => new Path2D());
    for (const wv of waves) {
      const front = (now - wv.t0) * wv.speed;
      const outer = front + BAND;
      const inner = Math.max(0, front - BAND);
      const r0 = Math.max(0, Math.floor((wv.y - outer - yOff) / sy));
      const r1 = Math.min(Math.ceil(h / sy) + SUB, Math.ceil((wv.y + outer - yOff) / sy));
      for (let row = r0; row <= r1; row++) {
        const y = yOff + row * sy + sy / 2;
        const dy = y - wv.y;
        if (Math.abs(dy) > outer) continue;
        const hi = Math.sqrt(outer * outer - dy * dy);
        const lo = inner > Math.abs(dy) ? Math.sqrt(inner * inner - dy * dy) : 0;
        for (const [xa, xb] of [[wv.x + lo, wv.x + hi], [wv.x - hi, wv.x - lo]]) {
          const c0 = Math.max(0, Math.ceil((xa - ox) / sx - 0.5));
          const c1 = Math.min(Math.ceil(w / sx) + SUB, Math.floor((xb - ox) / sx - 0.5));
          for (let col = c0; col <= c1; col++) {
            const x = ox + col * sx + sx / 2;
            const d = Math.hypot(x - wv.x, y - wv.y);
            if (d > wv.radius) continue;
            const band = Math.abs(d - front);
            if (band > BAND) continue;
            const amp = wv.falloff ? Math.pow(1 - d / wv.radius, wv.falloff) : 1;
            const k = amp * (1 - band / BAND);
            const lvl = Math.min(LEVELS - 1, Math.floor(k * LEVELS));
            if (k < 0.04) continue;
            const rr = R + k * 1.1;
            paths[lvl].moveTo(x + rr, y);
            paths[lvl].arc(x, y, rr, 0, Math.PI * 2);
          }
        }
      }
    }
    for (let i = 0; i < LEVELS; i++) {
      ctx.fillStyle = LIT[i];
      ctx.fill(paths[i]);
    }

    if (waves.length) schedule();
  }

  function schedule() {
    if (!raf && !document.hidden) raf = requestAnimationFrame(draw);
  }

  addEventListener('scroll', () => schedule(), { passive: true });
  document.addEventListener('visibilitychange', () => document.hidden || schedule());
  new ResizeObserver(measure).observe(document.documentElement);
  reduced.addEventListener('change', () => {
    if (reduced.matches) {
      waves.length = 0;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
  });

  const addWave = (x: number, y: number) => {
    if (reduced.matches) return;
    waves.push({ x, y, t0: performance.now(), radius: SHOCK_RADIUS, speed: SHOCK_SPEED, falloff: 1.5 });
    schedule();
  };

  // Same "click in place" rule as letter-ripple.ts: dragging to select text makes no wave.
  const MOVE_LIMIT = 5;
  let down: { x: number; y: number } | null = null;
  document.addEventListener('pointerdown', (e) => {
    down = null;
    if (e.pointerType !== 'mouse' || e.button !== 0) return;
    if ((e.target as Element | null)?.closest?.('a, button, input, textarea, select, .carousel, .tux-hover')) return;
    down = { x: e.clientX, y: e.clientY };
  });
  document.addEventListener('pointerup', (e) => {
    const start = down;
    down = null;
    if (!start || Math.hypot(e.clientX - start.x, e.clientY - start.y) > MOVE_LIMIT) return;
    if (getSelection()?.toString()) return;
    addWave(e.clientX, e.clientY);
  });

  measure();
}
