// The spinning wireframe cube: a port of Interactive-3D-Cube's Panel.java (Java Swing) to a canvas.
// Same math, same controls. Eight points, two rotations, and a divide by distance.

const SIDE = 1;
const FPS = 60;
const MIN_Z_NEAR = 2.5;
const MAX_Z_NEAR = 50;
const Z_NEAR_STEP = 0.1;

type Vec3 = [number, number, number];

// Corners: front (z = -1) bottom-left, bottom-right, top-right, top-left; then the same at the back.
const VERTICES: Vec3[] = [
  [-SIDE, -SIDE, -SIDE],
  [SIDE, -SIDE, -SIDE],
  [SIDE, SIDE, -SIDE],
  [-SIDE, SIDE, -SIDE],
  [-SIDE, -SIDE, SIDE],
  [SIDE, -SIDE, SIDE],
  [SIDE, SIDE, SIDE],
  [-SIDE, SIDE, SIDE],
];
const EDGES: [number, number][] = [
  [0, 1], [1, 2], [2, 3], [3, 0],
  [4, 5], [5, 6], [6, 7], [7, 4],
  [0, 4], [1, 5], [2, 6], [3, 7],
];

// java.awt.Color values, in the order of the 1 to 0 keys.
const COLORS: Record<string, string> = {
  Digit1: '#ff0000', // red
  Digit2: '#ffc800', // orange
  Digit3: '#ffff00', // yellow
  Digit4: '#00ff00', // green
  Digit5: '#0000ff', // blue
  Digit6: '#ff00ff', // magenta
  Digit7: '#ffafaf', // pink
  Digit8: '#404040', // dark gray
  Digit9: '#c0c0c0', // light gray
  Digit0: '#ffffff', // white
};

function rotateX(v: Vec3[], angle: number): Vec3[] {
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  return v.map(([x, y, z]) => [x, y * cos - z * sin, y * sin + z * cos]);
}

function rotateY(v: Vec3[], angle: number): Vec3[] {
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  return v.map(([x, y, z]) => [x * cos + z * sin, y, -x * sin + z * cos]);
}

const canvas = document.querySelector<HTMLCanvasElement>('#cube');
const ctx = canvas?.getContext('2d');

if (canvas && ctx) {
  // Square, so the cube stays a cube (the Java window was stretched to the screen's shape).
  const SIZE = 560;
  const dpr = Math.max(1, Math.round(window.devicePixelRatio || 1));
  canvas.width = SIZE * dpr;
  canvas.height = SIZE * dpr;

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  let zNear = 3;
  let showPoints = false;
  let lineColor = COLORS.Digit4;

  let xAngle = 0;
  let xStep = Math.PI / FPS / 2;
  let rotatingX = false;
  let savedRotatingX = false;

  let yAngle = 0;
  let yStep = -Math.PI / FPS / 2;
  let rotatingY = !reduceMotion;
  let savedRotatingY = true;

  let points: [number, number][] = [];

  const project = (): [number, number][] => {
    const rotated = rotateY(rotateX(VERTICES, xAngle), yAngle);
    return rotated.map(([x, y, z]) => {
      const px = x / (z + zNear);
      const py = y / (z + zNear);
      return [((px + SIDE) * SIZE) / 2, ((-py + SIDE) * SIZE) / 2];
    });
  };

  const tick = () => {
    if (rotatingX) xAngle += xStep;
    if (rotatingY) yAngle += yStep;
    points = project();
  };

  const draw = () => {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#000';
    ctx.fillRect(0, 0, SIZE, SIZE);
    if (showPoints) {
      ctx.fillStyle = '#fff';
      for (const [x, y] of points) ctx.fillRect(Math.floor(x) - 2, Math.floor(y) - 2, 4, 4);
    }
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (const [a, b] of EDGES) {
      ctx.moveTo(Math.floor(points[a][0]) + 0.5, Math.floor(points[a][1]) + 0.5);
      ctx.lineTo(Math.floor(points[b][0]) + 0.5, Math.floor(points[b][1]) + 0.5);
    }
    ctx.stroke();
  };

  // The same key handling as Panel.keyPressed, keyed by KeyboardEvent.code so the on-screen buttons share it.
  const press = (code: string) => {
    if (code === 'Space') {
      if (rotatingX || rotatingY) {
        savedRotatingX = rotatingX;
        savedRotatingY = rotatingY;
        rotatingX = false;
        rotatingY = false;
      } else {
        rotatingX = savedRotatingX;
        rotatingY = savedRotatingY;
      }
    }

    const rotatingLeft = yStep > 0;
    if (code === 'ArrowRight') {
      if (!rotatingY) {
        yStep = -Math.abs(yStep);
        rotatingY = true;
      } else if (rotatingLeft) {
        rotatingY = false;
      }
    } else if (code === 'ArrowLeft') {
      if (!rotatingY) {
        yStep = Math.abs(yStep);
        rotatingY = true;
      } else if (!rotatingLeft) {
        rotatingY = false;
      }
    }

    const rotatingUp = xStep > 0;
    if (code === 'ArrowUp') {
      if (!rotatingX) {
        xStep = Math.abs(xStep);
        rotatingX = true;
      } else if (!rotatingUp) {
        rotatingX = false;
      }
    } else if (code === 'ArrowDown') {
      if (!rotatingX) {
        xStep = -Math.abs(xStep);
        rotatingX = true;
      } else if (rotatingUp) {
        rotatingX = false;
      }
    }

    if (code === 'KeyW') {
      if (zNear > MIN_Z_NEAR) zNear -= Z_NEAR_STEP;
    } else if (code === 'KeyS') {
      if (zNear < MAX_Z_NEAR) zNear += Z_NEAR_STEP;
    }

    if (code === 'Period') {
      xStep *= 1.25;
      yStep *= 1.25;
    } else if (code === 'Comma') {
      xStep *= 0.75;
      yStep *= 0.75;
    }

    if (code in COLORS) lineColor = COLORS[code];

    if (code === 'Equal') showPoints = true;
    else if (code === 'Minus') showPoints = false;

    if (!running) {
      points = project();
      draw();
    }
  };

  const HANDLED = new Set([
    'Space', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Comma', 'Period', 'KeyW', 'KeyS', 'Equal', 'Minus',
    ...Object.keys(COLORS),
  ]);
  const ARROWS = new Set(['Space', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown']);

  // Keys only count while the cube is on screen, so Space and the arrows still scroll the rest of the page.
  let visible = true;
  new IntersectionObserver((entries) => {
    visible = entries.some((e) => e.isIntersecting);
  }).observe(canvas);

  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || !visible || !HANDLED.has(e.code)) return;
    if (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
    if (e.target instanceof HTMLButtonElement && e.code === 'Space') return;  // Space presses a focused button
    if (ARROWS.has(e.code)) e.preventDefault();
    press(e.code);
  });

  document.querySelectorAll<HTMLButtonElement>('[data-key]').forEach((button) => {
    button.addEventListener('click', () => press(button.dataset.key!));
  });

  // Fixed 60 steps a second, whatever the screen's refresh rate; paused while the tab is hidden.
  let running = true;
  let last = performance.now();
  let acc = 0;
  const frame = (now: number) => {
    acc += Math.min(now - last, 250);
    last = now;
    const step = 1000 / FPS;
    while (acc >= step) {
      tick();
      acc -= step;
    }
    draw();
    if (running) requestAnimationFrame(frame);
  };
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      running = false;
    } else if (!running) {
      running = true;
      last = performance.now();
      requestAnimationFrame(frame);
    }
  });

  points = project();
  requestAnimationFrame(frame);
}

export {};
