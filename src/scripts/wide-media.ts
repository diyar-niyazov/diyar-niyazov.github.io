// Tells the CSS how wide the scrollbar is, so full-window media (--wide) fits exactly with no sideways scroll.
const set = () =>
  document.documentElement.style.setProperty('--sbw', `${window.innerWidth - document.documentElement.clientWidth}px`);
set();
addEventListener('resize', set);
