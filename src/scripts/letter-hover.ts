// Plain text: every letter is its own hover target, so letters flash carnelian one by one
// under the pointer (see .ch in global.css). Code blocks, the Tux footer and form controls are
// left whole. Words stay unbroken: each word is wrapped in a nowrap span.
import { letterFrom } from './letter-utils';

const SKIP = 'pre, script, style, svg, button, input, textarea, select, .visually-hidden, [aria-hidden="true"], [data-no-letters]';

function split(node: Text) {
  const text = node.nodeValue ?? '';
  if (!text.trim()) return;
  const frag = document.createDocumentFragment();
  for (const part of text.split(/(\s+)/)) {
    if (!part) continue;
    if (/^\s+$/.test(part)) {
      frag.append(part);
      continue;
    }
    const word = document.createElement('span');
    word.className = 'w';
    for (const ch of part) {
      const c = document.createElement('span');
      c.className = 'ch';
      c.textContent = ch;
      word.append(c);
    }
    frag.append(word);
  }
  node.replaceWith(frag);
}

// The page text, plus the credit box that opens above Tux when you hover him.
for (const root of document.querySelectorAll('main, .tux-credit')) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => (n.parentElement?.closest(SKIP) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT),
  });
  const nodes: Text[] = [];
  while (walker.nextNode()) nodes.push(walker.currentNode as Text);
  nodes.forEach(split);
}

// Light only the hovered word.
let lit: HTMLElement | null = null;
const clear = () => {
  lit?.classList.remove('wd0');
  lit = null;
};
document.addEventListener('pointerover', (e) => {
  const word = letterFrom(e.target)?.closest<HTMLElement>('.w') ?? null;
  if (word === lit) return;
  clear();
  if (!word || word.closest('a')) return; // links already light up whole on their own
  word.classList.add('wd0');
  lit = word;
});
document.addEventListener('pointerleave', clear);
