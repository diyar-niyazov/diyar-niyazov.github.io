// Guestbook API (Cloudflare Worker + D1).
//   POST /api/sign          a visitor submits an entry (multipart form, optional small image) -> saved as pending
//   GET  /api/entries       approved entries only (never includes email)
//   GET  /api/image/:id     the image of an APPROVED entry
//   GET  /a/:id/:token      page for the owner: shows the entry with Approve / Reject buttons
//   POST /a/:id/:token      applies the decision (a button press, so email link scanners can't trigger it)
// Entries stay invisible until the owner approves them from the email.

export interface Env {
  DB: D1Database;
  ALLOWED_ORIGINS: string;
  TURNSTILE_SECRET: string;
  APPROVE_SECRET: string;
  APPROVAL_EMAIL: string;
  RESEND_API_KEY?: string; // missing locally: the email is printed to the console instead
}

const LIMITS = { name: 60, email: 120, website: 200, message: 1000, image: 800 * 1024 };
const MIN_FORM_SECONDS = 3; // humans take longer than this to fill the form
const PER_IP_PER_HOUR = 3;
const MAX_PENDING = 50; // protects the owner's inbox if someone floods the form
const MAX_LINKS_IN_MESSAGE = 1;

const enc = new TextEncoder();

// ---------- small helpers ----------
const hex = (buf: ArrayBuffer) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
async function sha256(s: string) {
  return hex(await crypto.subtle.digest('SHA-256', enc.encode(s)));
}
async function hmac(secret: string, data: string) {
  const key = await crypto.subtle.importKey('raw', enc.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', key, enc.encode(data)));
}
function safeEqual(a: string, b: string) {
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}
const esc = (s: string) =>
  s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);

function corsHeaders(req: Request, env: Env): Record<string, string> {
  const origin = req.headers.get('Origin') ?? '';
  const ok = env.ALLOWED_ORIGINS.split(',').map((s) => s.trim()).includes(origin);
  return ok ? { 'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Headers': 'Content-Type', Vary: 'Origin' } : {};
}
function json(req: Request, env: Env, body: unknown, status = 200, extra: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...corsHeaders(req, env), ...extra },
  });
}

// What the file really is, from its first bytes (the browser-supplied type is not trusted).
function sniffImage(b: Uint8Array): string | null {
  if (b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return 'image/jpeg';
  if (b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47) return 'image/png';
  if (b[0] === 0x52 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x46 && b[8] === 0x57 && b[9] === 0x45 && b[10] === 0x42 && b[11] === 0x50)
    return 'image/webp';
  if (b[0] === 0x47 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x38) return 'image/gif';
  if (b[4] === 0x66 && b[5] === 0x74 && b[6] === 0x79 && b[7] === 0x70 && b[8] === 0x61 && b[9] === 0x76 && b[10] === 0x69 && (b[11] === 0x66 || b[11] === 0x73))
    return 'image/avif';
  return null;
}

async function turnstileOk(env: Env, token: string, ip: string) {
  if (!token) {
    console.error('turnstile: browser sent no token');
    return false;
  }
  const body = new URLSearchParams({ secret: env.TURNSTILE_SECRET, response: token, remoteip: ip });
  const res = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', { method: 'POST', body });
  const data = (await res.json()) as { success?: boolean; 'error-codes'?: string[] };
  if (data.success !== true) console.error('turnstile rejected:', (data['error-codes'] ?? []).join(', ') || 'no codes');
  return data.success === true;
}

// ---------- email to the owner ----------
async function sendApprovalEmail(env: Env, origin: string, e: { id: string; name: string; email: string; website: string | null; message: string; hasImage: boolean }) {
  const token = await hmac(env.APPROVE_SECRET, e.id);
  const link = `${origin}/a/${e.id}/${token}`;
  const text = `New guestbook entry\n\nName: ${e.name}\nEmail: ${e.email || '-'}\nWebsite: ${e.website ?? '-'}\nImage: ${e.hasImage ? 'yes' : 'no'}\n\n${e.message}\n\nReview and approve or reject: ${link}\n`;
  const html = `<p><b>New guestbook entry</b></p>
<p>Name: ${esc(e.name)}<br>Email: ${esc(e.email || '-')}<br>Website: ${esc(e.website ?? '-')}<br>Image: ${e.hasImage ? 'yes' : 'no'}</p>
<blockquote style="white-space:pre-wrap">${esc(e.message)}</blockquote>
<p><a href="${link}">Review: approve or reject</a></p>`;

  if (!env.RESEND_API_KEY) {
    console.log(`[local] approval email to ${env.APPROVAL_EMAIL}:\n${text}`);
    return true;
  }
  const res = await fetch('https://api.resend.com/emails', {
    method: 'POST',
    headers: { Authorization: `Bearer ${env.RESEND_API_KEY}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      from: 'Guestbook <onboarding@resend.dev>',
      to: [env.APPROVAL_EMAIL],
      subject: `Guestbook: ${e.name}`,
      text,
      html,
    }),
  });
  if (!res.ok) console.error('resend rejected:', res.status, (await res.text()).slice(0, 500));
  return res.ok;
}

// ---------- routes ----------
async function sign(req: Request, env: Env): Promise<Response> {
  const fail = (error: string, status = 400) => json(req, env, { ok: false, error }, status);

  let form: FormData;
  try {
    form = await req.formData();
  } catch {
    return fail('Bad form.');
  }
  const str = (k: string) => String(form.get(k) ?? '').trim();

  // Bots: a hidden field humans never fill, and a form that was submitted impossibly fast.
  if (str('company')) return json(req, env, { ok: true }); // pretend success, store nothing
  const loadedAt = Number(str('t'));
  if (!loadedAt || Date.now() - loadedAt < MIN_FORM_SECONDS * 1000) return fail('Please take a moment and try again.');

  const ip = req.headers.get('CF-Connecting-IP') ?? 'unknown';
  if (!(await turnstileOk(env, str('cf-turnstile-response'), ip))) return fail('Spam check failed. Reload and try again.');

  const name = str('name');
  const email = str('email').toLowerCase();
  let website: string | null = str('website') || null;
  const message = str('message');
  if (name.length > LIMITS.name) return fail(`Name is too long (max ${LIMITS.name} characters).`);
  if (email && (email.length > LIMITS.email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) return fail('That email does not look valid.');
  if (message.length > LIMITS.message) return fail(`Message is too long (max ${LIMITS.message} characters).`);
  if ((message.match(/https?:\/\//gi) ?? []).length > MAX_LINKS_IN_MESSAGE) return fail('Please keep links out of the message; use the website field.');
  if (website) {
    if (website.length > LIMITS.website) return fail('Website is too long.');
    if (!/^[a-z][a-z0-9+.-]*:/i.test(website)) website = `https://${website}`;
    try {
      const u = new URL(website);
      if (u.protocol !== 'https:' && u.protocol !== 'http:') throw new Error();
      website = u.toString();
    } catch {
      return fail('Website must be a valid http(s) link.');
    }
  }

  // Optional image: size limit, and the real file type is checked from its bytes.
  let image: ArrayBuffer | null = null;
  let imageType: string | null = null;
  const file = form.get('image');
  if (file instanceof File && file.size > 0) {
    if (file.size > LIMITS.image) return fail('Image is too large after resizing.');
    const bytes = new Uint8Array(await file.arrayBuffer());
    imageType = sniffImage(bytes);
    if (!imageType) return fail('Image must be a JPG, PNG, WebP, GIF or AVIF.');
    image = bytes.buffer as ArrayBuffer;
  }

  if (!name && !email && !website && !message && !image) return fail('Please fill in at least something.');
  const shownName = name || 'Anonymous';

  const ipHash = await sha256(`${env.APPROVE_SECRET}|${ip}`);
  const msgHash = await sha256(message.toLowerCase().replace(/\s+/g, ' '));
  const now = Math.floor(Date.now() / 1000);

  const recent = await env.DB.prepare('SELECT COUNT(*) AS n FROM entries WHERE ip_hash = ? AND created > ?').bind(ipHash, now - 3600).first<{ n: number }>();
  if ((recent?.n ?? 0) >= PER_IP_PER_HOUR) return fail('Too many entries from you lately. Try again later.', 429);
  const pending = await env.DB.prepare("SELECT COUNT(*) AS n FROM entries WHERE status = 'pending'").first<{ n: number }>();
  if ((pending?.n ?? 0) >= MAX_PENDING) return fail('The guestbook is busy right now. Try again later.', 503);
  const dupe = message ? await env.DB.prepare('SELECT 1 FROM entries WHERE msg_hash = ? LIMIT 1').bind(msgHash).first() : null;
  if (dupe) return fail('That message was already sent.');

  const id = crypto.randomUUID().replace(/-/g, '');
  await env.DB.prepare(
    'INSERT INTO entries (id, name, email, website, message, image, image_type, status, created, ip_hash, msg_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
  )
    .bind(id, shownName, email, website, message, image, imageType, 'pending', now, ipHash, msgHash)
    .run();

  const sent = await sendApprovalEmail(env, new URL(req.url).origin, { id, name: shownName, email, website, message, hasImage: !!image });
  if (!sent) console.error('approval email failed for entry', id); // entry is kept as pending either way
  return json(req, env, { ok: true });
}

async function entries(req: Request, env: Env): Promise<Response> {
  const { results } = await env.DB.prepare(
    "SELECT id, name, website, message, created, image IS NOT NULL AS has_image FROM entries WHERE status = 'approved' ORDER BY created DESC LIMIT 200",
  ).all<{ id: string; name: string; website: string | null; message: string; created: number; has_image: number }>();
  return json(
    req,
    env,
    results.map((r) => ({ id: r.id, name: r.name, website: r.website, message: r.message, created: r.created, image: r.has_image ? `/api/image/${r.id}` : null })),
    200,
    { 'Cache-Control': 'public, max-age=60' },
  );
}

async function image(req: Request, env: Env, id: string): Promise<Response> {
  const row = await env.DB.prepare("SELECT image, image_type FROM entries WHERE id = ? AND status = 'approved' AND image IS NOT NULL").bind(id).first<{ image: number[]; image_type: string }>();
  if (!row) return new Response('Not found', { status: 404 });
  return new Response(new Uint8Array(row.image), {
    headers: {
      'Content-Type': row.image_type,
      'Cache-Control': 'public, max-age=86400',
      'X-Content-Type-Options': 'nosniff',
      'Cross-Origin-Resource-Policy': 'cross-origin',
    },
  });
}

const page = (body: string) =>
  new Response(
    `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Guestbook review</title>
<style>body{font:16px/1.5 ui-monospace,monospace;background:#131318;color:#ddd;max-width:60ch;margin:2rem auto;padding:0 1rem}blockquote{white-space:pre-wrap;border-left:2px solid #555;margin:1rem 0;padding-left:1rem}button{font:inherit;padding:.4rem 1rem;margin-right:.5rem;cursor:pointer}</style>${body}`,
    { headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' } },
  );

async function review(req: Request, env: Env, id: string, token: string): Promise<Response> {
  if (!safeEqual(token, await hmac(env.APPROVE_SECRET, id))) return page('<p>Invalid link.</p>');
  const row = await env.DB.prepare('SELECT * FROM entries WHERE id = ?').bind(id).first<{ name: string; email: string; website: string | null; message: string; status: string; image: number[] | null }>();
  if (!row) return page('<p>Entry not found.</p>');

  if (req.method === 'POST') {
    const action = String((await req.formData()).get('action'));
    if (action !== 'approve' && action !== 'reject') return page('<p>Bad request.</p>');
    await env.DB.prepare('UPDATE entries SET status = ? WHERE id = ?').bind(action === 'approve' ? 'approved' : 'rejected', id).run();
    return page(`<p>${action === 'approve' ? 'Approved. It is live on the guestbook.' : 'Rejected. It will never be shown.'}</p>`);
  }

  const img = row.image ? `<p><img src="/a/${id}/${token}/image" alt="" style="max-width:100%"></p>` : '';
  return page(`<h1>Guestbook entry (${esc(row.status)})</h1>
<p>Name: ${esc(row.name)}<br>Email: ${esc(row.email || '-')}<br>Website: ${esc(row.website ?? '-')}</p>
<blockquote>${esc(row.message)}</blockquote>${img}
<form method="post"><button name="action" value="approve">Approve</button><button name="action" value="reject">Reject</button></form>`);
}

async function reviewImage(env: Env, id: string, token: string): Promise<Response> {
  if (!safeEqual(token, await hmac(env.APPROVE_SECRET, id))) return new Response('Invalid', { status: 403 });
  const row = await env.DB.prepare('SELECT image, image_type FROM entries WHERE id = ? AND image IS NOT NULL').bind(id).first<{ image: number[]; image_type: string }>();
  if (!row) return new Response('Not found', { status: 404 });
  return new Response(new Uint8Array(row.image), { headers: { 'Content-Type': row.image_type, 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store' } });
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url);
    const path = url.pathname;
    try {
      if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: { ...corsHeaders(req, env), 'Access-Control-Allow-Methods': 'GET, POST' } });
      if (path === '/api/sign' && req.method === 'POST') return await sign(req, env);
      if (path === '/api/entries' && req.method === 'GET') return await entries(req, env);
      const img = path.match(/^\/api\/image\/([a-f0-9]{32})$/);
      if (img && req.method === 'GET') return await image(req, env, img[1]);
      const rimg = path.match(/^\/a\/([a-f0-9]{32})\/([a-f0-9]{64})\/image$/);
      if (rimg && req.method === 'GET') return await reviewImage(env, rimg[1], rimg[2]);
      const rev = path.match(/^\/a\/([a-f0-9]{32})\/([a-f0-9]{64})$/);
      if (rev && (req.method === 'GET' || req.method === 'POST')) return await review(req, env, rev[1], rev[2]);
      return new Response('Not found', { status: 404 });
    } catch (err) {
      console.error(err);
      return json(req, env, { ok: false, error: 'Something went wrong.' }, 500);
    }
  },
};
