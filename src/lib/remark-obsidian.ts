// Teaches the Markdown pipeline the bits of Obsidian syntax used in posts:
//   [[Note]], [[Note|text]], [[Note#Heading]]  -> links to /writing/<slug>
//   ![[image.png]]                             -> images from the vault's attachments/
//   > [!note] Title                            -> callouts
//
// Links to notes that are missing or unpublished become plain text (with a warning
// at build time), so a draft never leaks through a link.

import fs from 'node:fs';
import path from 'node:path';
import { parse as parseYaml } from 'yaml';
import { visit, SKIP } from 'unist-util-visit';
import type { Root, Text, PhrasingContent, Paragraph } from 'mdast';
import type { VFile } from 'vfile';

export const VAULT_DIR = path.resolve('src/content/writing');
const ATTACHMENTS_DIR = path.join(VAULT_DIR, 'attachments');
const IMAGE_DIRS = [ATTACHMENTS_DIR, path.join(VAULT_DIR, 'images')];
const IMAGE_EXT =/\.(png|jpe?g|gif|webp|avif|svg)$/i;
const WIKILINK = /(!?)\[\[([^\]|#]+)(#[^\]|]*)?(?:\|([^\]]*))?\]\]/g;
const CALLOUT = /^\[!([\w-]+)\][+-]?[ \t]*(.*)$/;

interface NoteInfo {
  slug?: string;
  publish: boolean;
}

const isHidden = (rel: string) => rel.split(path.sep).some((part) => part.startsWith('_') || part.startsWith('.'));

function readNotes(): Map<string, NoteInfo> {
  const notes = new Map<string, NoteInfo>();
  const files = fs.readdirSync(VAULT_DIR, { recursive: true }) as string[];
  for (const rel of files) {
    if (!rel.endsWith('.md') || isHidden(rel)) continue;
    const source = fs.readFileSync(path.join(VAULT_DIR, rel), 'utf8');
    const frontmatter = source.match(/^---\r?\n([\s\S]*?)\r?\n---/);
    const data = (frontmatter ? parseYaml(frontmatter[1]) : null) ?? {};
    const info: NoteInfo = {
      slug: typeof data.slug === 'string' && data.slug ? data.slug : undefined,
      publish: data.publish === true,
    };
    notes.set(path.basename(rel, '.md').toLowerCase(), info);
    if (typeof data.title === 'string') notes.set(data.title.toLowerCase(), info);
  }
  return notes;
}

function findAttachment(target: string): string | undefined {
  const direct = path.join(VAULT_DIR, target);
  if (target.includes('/') && fs.existsSync(direct)) return direct;
  for (const dir of IMAGE_DIRS) {
    const candidate = path.join(dir, path.basename(target));
    if (fs.existsSync(candidate)) return candidate;
  }
  return undefined;
}

export const headingSlug = (text: string) =>
  text
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s-]/gu, '')
    .replace(/\s+/g, '-');

function warn(file: VFile, message: string) {
  console.warn(`[obsidian] ${path.relative(process.cwd(), file.path ?? '')}: ${message}`);
}

function transformWikilinks(tree: Root, file: VFile, notes: Map<string, NoteInfo>) {
  const production = process.env.NODE_ENV === 'production';

  visit(tree, 'text', (node: Text, index, parent) => {
    if (!parent || index === undefined || !node.value.includes('[[')) return;

    const parts: PhrasingContent[] = [];
    let last = 0;
    for (const match of node.value.matchAll(WIKILINK)) {
      const [whole, bang, rawTarget, hash, alias] = match;
      const target = rawTarget.trim();
      if (match.index > last) parts.push({ type: 'text', value: node.value.slice(last, match.index) });
      last = match.index + whole.length;

      if (bang && IMAGE_EXT.test(target)) {
        const found = findAttachment(target);
        if (!found) {
          warn(file, `embedded image not found: ${target}`);
          continue;
        }
        let url = path.relative(path.dirname(file.path ?? VAULT_DIR), found).split(path.sep).join('/');
        if (!url.startsWith('.')) url = `./${url}`;
        // Obsidian uses ![[img.png|300]] for sizing; a bare number isn't alt text.
        const alt = alias && !/^\d+(x\d+)?$/.test(alias) ? alias : '';
        parts.push({ type: 'image', url, alt });
        continue;
      }

      const label = alias || (hash ? `${target} > ${hash.slice(1)}` : target);
      const note = notes.get(target.toLowerCase());
      const linkable = note?.slug && (note.publish || !production);
      if (!linkable) {
        if (!note) warn(file, `link to missing note: [[${target}]]`);
        else if (production) warn(file, `link to unpublished note rendered as text: [[${target}]]`);
        parts.push({ type: 'text', value: label });
        continue;
      }
      const anchor = hash ? `#${headingSlug(hash.slice(1))}` : '';
      parts.push({
        type: 'link',
        url: `/writing/${note.slug}/${anchor}`,
        children: [{ type: 'text', value: label }],
      });
    }

    if (parts.length === 0) return;
    if (last < node.value.length) parts.push({ type: 'text', value: node.value.slice(last) });
    parent.children.splice(index, 1, ...parts);
    return [SKIP, index + parts.length];
  });
}

function transformCallouts(tree: Root) {
  visit(tree, 'blockquote', (node) => {
    const first = node.children[0];
    if (first?.type !== 'paragraph') return;
    const lead = first.children[0];
    if (lead?.type !== 'text') return;

    const newline = lead.value.indexOf('\n');
    const firstLine = newline === -1 ? lead.value : lead.value.slice(0, newline);
    const match = firstLine.match(CALLOUT);
    if (!match) return;

    const type = match[1].toLowerCase();
    const title = match[2].trim() || type.charAt(0).toUpperCase() + type.slice(1);

    lead.value = newline === -1 ? '' : lead.value.slice(newline + 1);
    if (lead.value === '') first.children.shift();
    if (first.children.length === 0) node.children.shift();

    const titleNode: Paragraph = {
      type: 'paragraph',
      data: { hProperties: { className: ['callout-title'] } },
      children: [{ type: 'text', value: title }],
    };
    node.children.unshift(titleNode);
    node.data = {
      ...node.data,
      hName: 'aside',
      hProperties: { className: ['callout', `callout-${type}`] },
    };
  });
}

// A paragraph made only of two or more images (one per line, or side by side) becomes a carousel.
// A lone image stays an ordinary image. See src/scripts/carousel.ts and .carousel in prose.css.
function transformCarousels(tree: Root) {
  visit(tree, 'paragraph', (node: Paragraph) => {
    const images = node.children.filter((c) => c.type === 'image');
    const onlyImages = node.children.every(
      (c) => c.type === 'image' || c.type === 'break' || (c.type === 'text' && c.value.trim() === ''),
    );
    if (images.length < 2 || !onlyImages) return;
    node.children = images;
    node.data = { ...node.data, hName: 'div', hProperties: { className: ['carousel'] } };
  });
}

export default function remarkObsidian() {
  return (tree: Root, file: VFile) => {
    const notes = readNotes();
    transformWikilinks(tree, file, notes);
    transformCallouts(tree);
    transformCarousels(tree);
  };
}
