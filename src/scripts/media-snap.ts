// Keep the text below images and display math on the line grid by padding each
// one to a whole number of lines. Adapted from The Monospace Web (MIT).

// Carousel images are snapped as one unit (.carousel-wrap), not one by one.
const MEDIA = '.prose img:not(.carousel img), .prose .carousel-wrap, .prose .katex-display';

function lineHeight(): number {
  const probe = document.createElement('div');
  probe.style.cssText = 'position:absolute;visibility:hidden;height:var(--lh)';
  document.body.appendChild(probe);
  const height = probe.getBoundingClientRect().height;
  probe.remove();
  return height;
}

function snap() {
  const lh = lineHeight();
  for (const el of document.querySelectorAll<HTMLElement>(MEDIA)) {
    el.style.paddingBottom = '';
    const height = el.getBoundingClientRect().height;
    if (height === 0) continue;
    const remainder = height % lh;
    if (remainder > 0.5) el.style.paddingBottom = `${lh - remainder}px`;
  }
}

if (document.querySelector(MEDIA)) {
  snap();
  for (const img of document.querySelectorAll('.prose img')) img.addEventListener('load', snap);
  window.addEventListener('resize', () => requestAnimationFrame(snap));
  document.fonts.ready.then(snap);
}
