// Guestbook backend (the Cloudflare Worker in /worker). Locally `npm run dev` inside worker/ serves it on :8787.
// After deploying, put the Worker's URL below (printed by `npx wrangler deploy`).
const PROD_API = 'https://guestbook.diyar-niyazov.workers.dev';

export const GUESTBOOK_API = import.meta.env.DEV ? 'http://localhost:8787' : PROD_API;

// Turnstile site key: public by design. In dev, Cloudflare's published always-pass test key.
export const TURNSTILE_SITE_KEY = import.meta.env.DEV ? '1x00000000000000000000AA' : '0x4AAAAAAGgt8iyPO0COKrtZ';
