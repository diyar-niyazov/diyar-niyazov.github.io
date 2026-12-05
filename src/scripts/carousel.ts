// Image carousels: a row of images that scroll-snaps sideways. The Markdown pipeline emits
// <div class="carousel"><img>…</div> (see remark-obsidian.ts); without JS it still scrolls.
// Here it gets a wrapper with prev/next buttons and a position counter, and arrow-key support.
export {};

for (const track of document.querySelectorAll<HTMLElement>('.prose .carousel')) {
  const slides = [...track.querySelectorAll<HTMLElement>('img')];
  if (slides.length < 2) continue;

  const wrap = document.createElement('div');
  wrap.className = 'carousel-wrap';
  track.replaceWith(wrap);
  wrap.append(track);

  const nav = document.createElement('div');
  nav.className = 'carousel-nav';
  const prev = document.createElement('button');
  const next = document.createElement('button');
  const count = document.createElement('span');
  prev.type = next.type = 'button';
  prev.textContent = '< prev';
  next.textContent = 'next >';
  prev.setAttribute('aria-label', 'Previous image');
  next.setAttribute('aria-label', 'Next image');
  count.setAttribute('aria-live', 'polite');
  nav.append(prev, count, next);
  wrap.append(nav);

  track.tabIndex = 0;
  track.setAttribute('role', 'group');
  track.setAttribute('aria-roledescription', 'carousel');

  const current = () => Math.round(track.scrollLeft / track.clientWidth);
  const go = (i: number) => {
    const n = Math.max(0, Math.min(slides.length - 1, i));
    track.scrollTo({ left: n * track.clientWidth, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  };
  const update = () => {
    const i = current();
    count.textContent = `${i + 1}/${slides.length}`;
    prev.disabled = i === 0;
    next.disabled = i === slides.length - 1;
  };

  prev.addEventListener('click', () => go(current() - 1));
  next.addEventListener('click', () => go(current() + 1));
  track.addEventListener('scroll', () => requestAnimationFrame(update), { passive: true });
  track.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowLeft') go(current() - 1);
    else if (e.key === 'ArrowRight') go(current() + 1);
    else return;
    e.preventDefault();
  });
  window.addEventListener('resize', () => go(current()));
  update();
}
