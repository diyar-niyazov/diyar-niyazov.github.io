// Flappy Bird: a port of my Java Swing clone (GamePanel.java, Bird.java, Pipes.java) to a canvas.
// Same numbers as the Java version at scale 1: a 288x512 screen, 60 updates a second, gravity 0.45.

const W = 288;
const H = 512;
const GROUND = 112;
const UPS = 60;

const BIRD_W = 34;
const BIRD_H = 24;
const ACCELERATION = 0.45;
const START_VELOCITY = -8.5;
const FLAP_VELOCITY = -7;

const PIPE_W = 52;
const PIPE_H = 320;
const GAP = 130;
const SCROLL = 2;

const BASE = '/demos/flappy-bird';
const SPRITES = [
  '0', '1', '2', '3', '4', '5', '6', '7', '8', '9',
  'background-day', 'base', 'message', 'gameover', 'scoreboard',
  'bronze-medal', 'silver-medal', 'gold-medal', 'platinum-medal',
  'pipe-top-green', 'pipe-bottom-green',
  'yellow-bird-upflap', 'yellow-bird-midflap', 'yellow-bird-downflap', 'yellow-bird-dead',
];
const SOUNDS = ['wing', 'point', 'hit', 'die', 'swoosh'] as const;
type Sound = (typeof SOUNDS)[number];

interface Pipes {
  x: number;
  topY: number;
  bottomY: number;
  scored: boolean;
}

const canvas = document.querySelector<HTMLCanvasElement>('#flappy');
const ctx = canvas?.getContext('2d');
const soundButton = document.querySelector<HTMLButtonElement>('#sound');

if (canvas && ctx) {
  canvas.width = W;
  canvas.height = H;
  ctx.imageSmoothingEnabled = false;

  // ---------------------------------------------------------------------------------------- assets
  const images: Record<string, HTMLImageElement> = {};
  const loaded = Promise.all(
    SPRITES.map(
      (name) =>
        new Promise<void>((resolve) => {
          const img = new Image();
          img.onload = () => resolve();
          img.onerror = () => resolve();
          img.src = `${BASE}/sprites/${name}.png`;
          images[name] = img;
        }),
    ),
  );

  // Sounds load on the first tap or key press (browsers block audio before that).
  let soundOn = true;
  let sounds: Partial<Record<Sound, HTMLAudioElement>> | null = null;
  const loadSounds = () => {
    if (sounds) return;
    sounds = {};
    for (const name of SOUNDS) {
      const audio = new Audio(`${BASE}/audio/${name}.wav`);
      audio.preload = 'auto';
      sounds[name] = audio;
    }
  };
  const play = (name: Sound) => {
    if (!soundOn || !sounds) return;
    const audio = sounds[name];
    if (!audio) return;
    audio.currentTime = 0;
    audio.play().catch(() => {});
  };
  soundButton?.addEventListener('click', () => {
    soundOn = !soundOn;
    soundButton.textContent = `sound: ${soundOn ? 'on' : 'off'}`;
    soundButton.setAttribute('aria-pressed', String(soundOn));
    if (soundOn) loadSounds();
  });

  // The best score is kept in this browser (the Java version writes HighScore.txt).
  const STORE = 'flappy-high-score';
  let highScore = 0;
  try {
    highScore = Number.parseInt(localStorage.getItem(STORE) ?? '0', 10) || 0;
  } catch {
    /* storage blocked: the best score just lasts until the page closes */
  }
  const saveHighScore = (score: number) => {
    if (highScore >= score) return;
    highScore = score;
    try {
      localStorage.setItem(STORE, String(score));
    } catch {
      /* ignore */
    }
  };

  // ---------------------------------------------------------------------------------------- state
  let birdY = 0;
  let velocity = START_VELOCITY;
  const birdX = 34;
  let pipes: Pipes[] = [];
  let score = 0;
  let flapIndex = 0;
  let updateCount = 0;
  let bgX = 0;
  let bgX2 = W;
  let running = false;
  let gameOver = false;
  let falling = false;
  let fallen = false;

  const newPipes = (): Pipes => {
    const gapCenter = 5 * 24 + Math.floor(Math.random() * 7 * 24);
    return { x: W, topY: gapCenter - GAP / 2 - PIPE_H, bottomY: gapCenter + GAP / 2, scored: false };
  };

  const resetBird = () => {
    birdY = (H - GROUND) / 2 - BIRD_H / 2;
    velocity = START_VELOCITY;
  };

  const resetGame = () => {
    running = true;
    gameOver = false;
    falling = false;
    fallen = false;
    resetBird();
    pipes = [newPipes()];
    score = 0;
    updateCount = 0;
    bgX = 0;
    bgX2 = W;
  };
  resetBird();

  const checkCollision = () => {
    const left = birdX + 4;
    const right = birdX + (BIRD_W - 3);
    const top = birdY - 2;
    const bottom = birdY + (BIRD_H - 1);
    const p = pipes[0];
    const xOverlap = right >= p.x && left <= p.x + PIPE_W;
    const yOverlap = top <= p.topY + PIPE_H || bottom >= p.bottomY;
    if (xOverlap && yOverlap) {
      play('hit');
      gameOver = true;
      falling = true;
      saveHighScore(score);
      fallen = true;
      play('die');
    }
  };

  const update = () => {
    if (!gameOver && !falling) {
      checkCollision();
    } else if (falling) {
      birdY += 1;
      if (birdY + BIRD_W + velocity >= H - GROUND) {
        birdY = H - GROUND - BIRD_W;
        running = false;
        falling = false;
        return;
      }
    }

    // Pipe spawning, scoring and cleanup
    const first = pipes[0];
    const last = pipes[pipes.length - 1];
    if (last.x <= W / 2) {
      pipes.push(newPipes());
    } else if (!gameOver && first.x + 26 <= 51 && !first.scored) {
      score += 1;
      play('point');
      first.scored = true;
    }
    if (first.x <= -52) pipes.shift();

    // Bird physics (the Java version truncates the position to whole pixels)
    birdY = Math.trunc(birdY + velocity);
    velocity += ACCELERATION;

    if (updateCount % 7 === 0) flapIndex = (flapIndex + 1) % 3;

    // Floor collision
    if (!falling && birdY >= H - (GROUND + BIRD_H)) {
      birdY = H - (GROUND + BIRD_H);
      running = false;
      gameOver = true;
      saveHighScore(score);
      play('hit');
    }

    // Scroll the background, the ground and the pipes
    bgX -= SCROLL;
    bgX2 -= SCROLL;
    for (const p of pipes) p.x -= SCROLL;
    if (bgX <= -W) bgX = W;
    if (bgX2 <= -W) bgX2 = W;
  };

  const tick = () => {
    if (!running) return;
    update();
    updateCount += 1;
  };

  // ---------------------------------------------------------------------------------------- input
  const flap = () => {
    loadSounds();
    if ((gameOver || !running) && !falling) {
      const first = !sounds?.swoosh?.currentTime;
      resetGame();
      if (first) play('swoosh');
    } else if (!falling) {
      velocity = FLAP_VELOCITY;
      play('wing');
    }
  };

  canvas.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    flap();
  });

  // Space and the up arrow flap while the game is on screen, so the page still scrolls normally elsewhere.
  let visible = true;
  new IntersectionObserver((entries) => {
    visible = entries.some((e) => e.isIntersecting);
  }).observe(canvas);
  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || !visible) return;
    if (e.code !== 'Space' && e.code !== 'ArrowUp') return;
    if (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT|BUTTON|A)$/.test(e.target.tagName)) return;
    e.preventDefault();
    flap();
  });

  // ---------------------------------------------------------------------------------------- render
  const sprite = (name: string) => images[name];

  // Digits centred at the top, the way the Java version lays them out: last digit nearest the middle.
  const drawScore = () => {
    let total = 0;
    for (const ch of [...String(score)].reverse()) {
      const img = sprite(ch);
      ctx.drawImage(img, W / 2 - (Math.floor(img.width / 2) + total), Math.floor(img.height / 2));
      total += img.width;
    }
  };

  // A number at half size, left to right from (x, y), as on the scoreboard.
  const drawSmallNumber = (value: number, x: number, y: number) => {
    let total = 0;
    for (const ch of String(value)) {
      const img = sprite(ch);
      ctx.drawImage(img, x + Math.floor(total / 2), y, Math.floor(img.width / 2), Math.floor(img.height / 2));
      total += img.width;
    }
  };

  const draw = () => {
    ctx.drawImage(sprite('background-day'), bgX, 0, W, H);
    ctx.drawImage(sprite('background-day'), bgX2, 0, W, H);

    if (!running && !gameOver) {
      ctx.drawImage(sprite('message'), W / 2 - Math.floor(184 / 2), Math.floor(H / 2) - Math.floor(267 / 2), 184, 267);
    }

    for (const p of pipes) {
      ctx.drawImage(sprite('pipe-top-green'), p.x, p.topY, PIPE_W + 1, PIPE_H);
      ctx.drawImage(sprite('pipe-bottom-green'), p.x, p.bottomY, PIPE_W + 1, PIPE_H);
    }

    ctx.drawImage(sprite('base'), bgX, H - GROUND, W, GROUND);
    ctx.drawImage(sprite('base'), bgX2, H - GROUND, W, GROUND);

    const bird = fallen
      ? sprite('yellow-bird-dead')
      : sprite(['yellow-bird-upflap', 'yellow-bird-midflap', 'yellow-bird-downflap'][flapIndex]);
    ctx.drawImage(bird, birdX, Math.round(birdY));

    drawScore();

    if (gameOver && !falling) {
      ctx.drawImage(sprite('gameover'), W / 2 - 96, Math.floor(H / 4), 192, 42);
      const board = sprite('scoreboard');
      const boardX = W / 2 - board.width;
      ctx.drawImage(board, boardX, Math.floor(H / 2) - Math.floor(board.height / 2), board.width * 2, board.height * 2);

      const tier = highScore >= 40 ? 'platinum' : highScore >= 30 ? 'gold' : highScore >= 20 ? 'silver' : highScore >= 10 ? 'bronze' : '';
      if (tier) {
        const medal = sprite(`${tier}-medal`);
        ctx.drawImage(medal, boardX + 27, Math.floor(H / 2) + 15, medal.width * 2, medal.height * 2);
      }
      drawSmallNumber(score, boardX + 175, Math.floor(H / 2) + 8);
      drawSmallNumber(highScore, boardX + 175, Math.floor(H / 2) + 48);
    }
  };

  // ---------------------------------------------------------------------------------------- sizing
  // Scale the 288x512 screen up to fit: whole-number steps once it's at least 2x, so the pixels stay even.
  const resize = () => {
    const frame = canvas.parentElement!;
    const availW = frame.clientWidth;
    const availH = Math.max(256, window.innerHeight * 0.78);
    let s = Math.min(availW / W, availH / H);
    if (s >= 2) s = Math.floor(s);
    canvas.style.width = `${Math.floor(W * s)}px`;
  };
  new ResizeObserver(resize).observe(canvas.parentElement!);
  window.addEventListener('resize', resize);
  resize();

  // ---------------------------------------------------------------------------------------- loop
  let last = performance.now();
  let acc = 0;
  let paused = false;
  const frame = (now: number) => {
    if (paused) return;
    acc += Math.min(now - last, 250);
    last = now;
    const step = 1000 / UPS;
    if (!visible) {
      acc = 0;                       // off screen: stand still
    }
    while (acc >= step) {
      tick();
      acc -= step;
    }
    draw();
    requestAnimationFrame(frame);
  };
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      paused = true;
    } else if (paused) {
      paused = false;
      last = performance.now();
      requestAnimationFrame(frame);
    }
  });

  loaded.then(() => requestAnimationFrame(frame));
}

export {};
