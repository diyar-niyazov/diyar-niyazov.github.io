import { getCollection, type CollectionEntry } from 'astro:content';

export type Post = CollectionEntry<'writing'>;

/** Published posts, newest first. In `astro dev`, drafts are included too. */
export async function getPosts(): Promise<Post[]> {
  const all = await getCollection('writing', ({ data }) => import.meta.env.DEV || data.publish === true);
  return all.sort((a, b) => b.data.date.getTime() - a.data.date.getTime());
}

export const isDraft = (post: Post) => post.data.publish !== true;

export const postUrl = (post: Post) => `/writing/${post.id}/`;

/** 2026-11-02 */
export const isoDate = (date: Date) => date.toISOString().slice(0, 10);

/** 11-02 */
export const monthDay = (date: Date) => isoDate(date).slice(5);

export function groupByYear(posts: Post[]): [number, Post[]][] {
  const groups = new Map<number, Post[]>();
  for (const post of posts) {
    const year = post.data.date.getUTCFullYear();
    groups.set(year, [...(groups.get(year) ?? []), post]);
  }
  return [...groups.entries()];
}

/** Show a table of contents when a post has at least 3 h2/h3 headings, unless `toc: false`. */
export function tocHeadings<T extends { depth: number; slug: string }>(post: Post, headings: T[]): T[] {
  if (post.data.toc === false) return [];
  const usable = headings.filter((h) => (h.depth === 2 || h.depth === 3) && h.slug !== 'footnote-label');
  return usable.length >= 3 ? usable : [];
}

/** Plain-text opening of a post's Markdown, cut at a word boundary: used as its search snippet. */
export function excerpt(markdown: string, max = 155): string {
  const text = markdown
    .replace(/```[\s\S]*?```/g, ' ')                    // code blocks
    .replace(/\$\$[\s\S]*?\$\$/g, ' ')                  // display math
    .replace(/!\[\[[^\]]*\]\]/g, ' ')                   // ![[embeds]]
    .replace(/\[\[([^\]|]*\|)?([^\]]*)\]\]/g, '$2')      // [[wikilinks|label]]
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')              // images
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')            // [links](url)
    .replace(/^#+\s+/gm, '')                            // heading marks
    .replace(/[*_`>~]/g, '')                             // emphasis, code, quotes
    .replace(/\s+/g, ' ')
    .trim();
  if (text.length <= max) return text;
  return text.slice(0, text.lastIndexOf(' ', max)).replace(/[,;:\s-]+$/, '') + '…';
}
