// Click shockwave: letters near the click get a small push away from it and a faint carnelian
// tint as the wavefront passes, then settle back.
import { getLetters, SHOCK_RADIUS, SHOCK_SPEED } from './letter-utils';

const enabled = matchMedia('(hover: hover) and (pointer: fine)');
const reduced = matchMedia('(prefers-reduced-motion: reduce)');

type Wave = { push: number; radius: number; speed: number; duration: number; tint: number; falloff: number };

const NORMAL: Wave = { push: 40, radius: SHOCK_RADIUS, speed: SHOCK_SPEED, duration: 480, tint: 12, falloff: 1.5 };
function ripple(cx: number, cy: number, w: Wave) {
  for (const el of getLetters()) {
    const r = el.getBoundingClientRect();
    const dx = r.left + r.width / 2 - cx;
    const dy = r.top + r.height / 2 - cy;
    const dist = Math.hypot(dx, dy);
    if (dist > w.radius) continue;

    const amp = w.falloff ? Math.pow(1 - dist / w.radius, w.falloff) : 1;
    const k = dist < 1 ? 0 : (w.push * amp) / dist;
    el.animate(
      [
        { transform: 'translate(0, 0)' },
        {
          offset: 0.3,
          transform: `translate(${dx * k}px, ${dy * k}px)`,
          color: `color-mix(in srgb, var(--carnelian) ${Math.min(100, Math.round(amp * w.tint * 100))}%, var(--fg))`,
        },
        { transform: 'translate(0, 0)' },
      ],
      { duration: w.duration, delay: dist / w.speed, easing: 'ease-out' },
    );
  }
}

// Only a click (press and release in place) makes a ripple; dragging to select text does not.
const MOVE_LIMIT = 5; // px
let down: { x: number; y: number } | null = null;

document.addEventListener('pointerdown', (e) => {
  down = null;
  if (!enabled.matches || reduced.matches || e.pointerType !== 'mouse' || e.button !== 0) return;
  if ((e.target as Element | null)?.closest?.('a, button, input, textarea, select, .carousel, .tux-hover')) return;
  down = { x: e.clientX, y: e.clientY };
});

document.addEventListener('pointerup', (e) => {
  const start = down;
  down = null;
  if (!start || Math.hypot(e.clientX - start.x, e.clientY - start.y) > MOVE_LIMIT) return;
  if (getSelection()?.toString()) return; // a double-click that selected a word
  ripple(e.clientX, e.clientY, NORMAL);
});
