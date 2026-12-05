// Build-time images: social preview cards and the favicon, rendered with Satori + resvg.

import fs from 'node:fs';
import path from 'node:path';
import satori from 'satori';
import { Resvg } from '@resvg/resvg-js';

// Night still of the footer scene at 2× (written by scripts/pixel-scene.py).
const scenePng = fs.readFileSync(path.resolve('src/assets/scene-still.png'));
const SCENE = { width: 690, height: 160 };

const fontDir = path.resolve('node_modules/@fontsource/jetbrains-mono/files');
const fonts = [
  { name: 'JetBrains Mono', weight: 400 as const, style: 'normal' as const, data: fs.readFileSync(path.join(fontDir, 'jetbrains-mono-latin-400-normal.woff')) },
  { name: 'JetBrains Mono', weight: 700 as const, style: 'normal' as const, data: fs.readFileSync(path.join(fontDir, 'jetbrains-mono-latin-700-normal.woff')) },
];

const color = {
  bg: '#131318',
  fg: '#e4e1e9',
  fg2: '#c7c5d0',
  dim: '#8e8c98',
  accent: '#bfc2ff',
};

type Node = { type: string; props: Record<string, unknown> };
const h = (type: string, style: Record<string, unknown>, children?: unknown, extra: Record<string, unknown> = {}): Node => ({
  type,
  props: { style, children, ...extra },
});

/** 1200×630 PNG card: title in the accent-bordered box, the site URL, and Tux. */
export async function ogImage(title: string, subtitle: string): Promise<Buffer> {
  const tree = h(
    'div',
    {
      // Satori sizes boxes content-box: 1200×630 minus the padding.
      width: 1200 - 160,
      height: 630 - 144,
      display: 'flex',
      flexDirection: 'column',
      padding: '72px 80px',
      backgroundColor: color.bg,
      fontFamily: 'JetBrains Mono',
    },
    [
      h(
        'div',
        {
          display: 'flex',
          flexDirection: 'column',
          alignSelf: 'flex-start',
          maxWidth: '100%',
          padding: '28px 44px',
          border: `2px solid ${color.accent}`,
        },
        [
          h('div', { fontSize: 56, fontWeight: 700, lineHeight: 1.3, color: color.fg }, title),
          h('div', { fontSize: 30, lineHeight: 1.5, marginTop: 12, color: color.fg2 }, subtitle),
        ],
      ),
      h('div', { flexGrow: 1 }),
      h('div', { fontSize: 28, lineHeight: 1.5, color: color.dim }, 'diyar-niyazov.github.io'),
    ],
  );

  // The winter scene is spliced in as an <image> after Satori lays out the text;
  // Satori's own <img> handling misplaces embedded images.
  const card = await satori(tree as never, { width: 1200, height: 630, fonts });
  // Drawn at its native 2× size so the pixels stay square and sharp.
  const sceneTag = `<image x="${1200 - 40 - SCENE.width}" y="${630 - 24 - SCENE.height}" width="${SCENE.width}" height="${SCENE.height}" image-rendering="optimizeSpeed" href="data:image/png;base64,${scenePng.toString('base64')}"/>`;
  const svg = card.replace(/<\/svg>\s*$/, `${sceneTag}</svg>`);
  return new Resvg(svg, { fitTo: { mode: 'width', value: 1200 } }).render().asPng();
}

/** "DN" in plain white JetBrains Mono on a transparent background, as SVG paths (no font needed). */
export async function faviconSvg(): Promise<string> {
  const tree = h(
    'div',
    {
      width: '100%',
      height: '100%',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      color: '#ffffff',
      fontFamily: 'JetBrains Mono',
      fontWeight: 700,
      fontSize: 38,
      letterSpacing: -1,
    },
    'DN',
  );
  return satori(tree as never, { width: 64, height: 64, fonts });
}

export async function faviconPng(size: number): Promise<Buffer> {
  return new Resvg(await faviconSvg(), { fitTo: { mode: 'width', value: size } }).render().asPng();
}
