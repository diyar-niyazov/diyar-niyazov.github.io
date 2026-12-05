import { faviconSvg } from '../lib/og';

export async function GET() {
  return new Response(await faviconSvg(), { headers: { 'Content-Type': 'image/svg+xml' } });
}
