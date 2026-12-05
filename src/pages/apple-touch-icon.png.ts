import { faviconPng } from '../lib/og';

export async function GET() {
  return new Response(new Uint8Array(await faviconPng(180)), { headers: { 'Content-Type': 'image/png' } });
}
