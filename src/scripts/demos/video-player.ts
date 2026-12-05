// A custom player for the Galaxy Maps demo video. The video itself is a YouTube embed, but its own
// controls are switched off (controls=0) and this site's controls drive it through the IFrame API.
// Nothing from YouTube loads until the first click on play.
export {};

const root = document.getElementById('player') as HTMLElement | null;
if (root) init(root);

function init(root: HTMLElement) {
  const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
  const cover = $('cover');
  const label = $('cover-label');
  const toggle = $('toggle');
  const seek = $('seek');
  const fill = $('fill');
  const time = $('time');
  const full = $('full');
  const videoId = root.dataset.video!;

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  type YTPlayer = any;
  let player: YTPlayer = null;
  let loading: Promise<void> | null = null;
  let ready = false;
  let wantPlay = false;
  let ticker = 0;
  let dragging = false;

  const fmt = (s: number) => {
    s = Math.max(0, Math.floor(s || 0));
    const m = Math.floor(s / 60);
    return `${m}:${String(s % 60).padStart(2, '0')}`;
  };

  const setState = (state: string) => {
    root.dataset.state = state;
    const playing = state === 'playing' || state === 'buffering';
    toggle.textContent = playing ? 'pause' : 'play';
    toggle.setAttribute('aria-label', playing ? 'Pause' : 'Play');
    cover.setAttribute('aria-label', playing ? 'Pause video' : 'Play video');
    label.textContent =
      state === 'loading' ? 'loading…' : state === 'ended' ? '↺ replay' : '▶ play';
  };

  const render = () => {
    if (!ready) return;
    const d = player.getDuration() || 0;
    const t = player.getCurrentTime() || 0;
    const pct = d ? (t / d) * 100 : 0;
    fill.style.width = `${pct}%`;
    seek.setAttribute('aria-valuenow', String(Math.round(pct)));
    seek.setAttribute('aria-valuetext', `${fmt(t)} of ${fmt(d)}`);
    time.textContent = `${fmt(t)} / ${fmt(d)}`;
  };

  function loadApi(): Promise<void> {
    loading ??= new Promise((resolve) => {
      const w = window as unknown as { YT?: { Player: unknown }; onYouTubeIframeAPIReady?: () => void };
      if (w.YT?.Player) return resolve();
      w.onYouTubeIframeAPIReady = () => resolve();
      const s = document.createElement('script');
      s.src = 'https://www.youtube.com/iframe_api';
      document.head.append(s);
    });
    return loading;
  }

  async function start() {
    wantPlay = true;
    if (player) return;
    setState('loading');
    await loadApi();
    const YT = (window as unknown as { YT: { Player: new (el: string, o: object) => YTPlayer; PlayerState: Record<string, number> } }).YT;
    const S = YT.PlayerState;
    player = new YT.Player('yt', {
      host: 'https://www.youtube-nocookie.com',
      videoId,
      playerVars: {
        controls: 0, // our own controls
        disablekb: 1,
        fs: 0,
        rel: 0,
        iv_load_policy: 3,
        playsinline: 1,
        modestbranding: 1,
        origin: location.origin,
      },
      events: {
        onReady: () => {
          ready = true;
          player.mute(); // the demo has no audio track, so keep it silent
          render();
          if (wantPlay) player.playVideo();
        },
        onStateChange: (e: { data: number }) => {
          if (e.data === S.PLAYING) setState('playing');
          else if (e.data === S.BUFFERING) setState('buffering');
          else if (e.data === S.ENDED) setState('ended');
          else setState('paused');
          render();
        },
        onError: () => {
          label.textContent = 'video unavailable';
          setState('paused');
          label.textContent = 'unavailable here — open on YouTube';
        },
      },
    });
    clearInterval(ticker);
    ticker = window.setInterval(() => !dragging && render(), 250);
  }

  const playing = () => root.dataset.state === 'playing' || root.dataset.state === 'buffering';

  function togglePlay() {
    if (!player || !ready) return void start();
    if (root!.dataset.state === 'ended') player.seekTo(0, true);
    if (playing()) {
      wantPlay = false;
      player.pauseVideo();
    } else {
      wantPlay = true;
      player.playVideo();
    }
  }

  const seekBy = (delta: number) => {
    if (!ready) return;
    player.seekTo(Math.max(0, Math.min(player.getDuration(), player.getCurrentTime() + delta)), true);
    render();
  };

  const seekToPointer = (e: PointerEvent) => {
    if (!ready) return;
    const r = seek.getBoundingClientRect();
    const f = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
    player.seekTo(f * player.getDuration(), true);
    fill.style.width = `${f * 100}%`;
    time.textContent = `${fmt(f * player.getDuration())} / ${fmt(player.getDuration())}`;
  };

  const toggleFull = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void root.requestFullscreen?.();
  };

  cover.addEventListener('click', togglePlay);
  toggle.addEventListener('click', togglePlay);
  full.addEventListener('click', toggleFull);
  if (!document.fullscreenEnabled) full.hidden = true;

  seek.addEventListener('pointerdown', (e) => {
    dragging = true;
    seek.classList.add('dragging');
    seek.setPointerCapture(e.pointerId);
    seekToPointer(e);
  });
  seek.addEventListener('pointermove', (e) => dragging && seekToPointer(e));
  const endDrag = () => {
    dragging = false;
    seek.classList.remove('dragging');
  };
  seek.addEventListener('pointerup', endDrag);
  seek.addEventListener('pointercancel', endDrag);

  root.addEventListener('keydown', (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const onButton = (e.target as HTMLElement).closest('button');
    const k = e.key.toLowerCase();
    if (k === 'arrowleft') seekBy(-5);
    else if (k === 'arrowright') seekBy(5);
    else if (k === 'f') toggleFull();
    else if (k === ' ' && !onButton) togglePlay();
    else return;
    e.preventDefault();
  });
  // Space/k anywhere on the page while the video is in view, as long as nothing else is focused.
  document.addEventListener('keydown', (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey || root.contains(e.target as Node)) return;
    const t = e.target as HTMLElement;
    if (t.closest('input, textarea, select, button, a, [contenteditable]')) return;
    if (e.key === ' ' || e.key.toLowerCase() === 'k') {
      e.preventDefault();
      togglePlay();
    }
  });

  setState('idle');
}
