// Shared by the letter effects (hover spread, click shockwave).
// Click shockwave geometry (letter-ripple.ts).
export const SHOCK_SPEED = 0.3; // px per ms
export const SHOCK_RADIUS = 180; // px

// Built lazily: letter-hover.ts splits the text into .ch spans after its imports have run.
let letters: HTMLElement[] | null = null;
export const getLetters = () => (letters ??= [...document.querySelectorAll<HTMLElement>('main .ch, .tux-credit .ch')]);

export const letterFrom = (target: EventTarget | null) =>
  ((target as Element | null)?.closest?.('.ch') as HTMLElement | null) ?? null;
