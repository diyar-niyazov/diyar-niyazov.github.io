import { defineCollection } from 'astro:content';
import { glob } from 'astro/loaders';
import { z } from 'astro/zod';

// src/content/writing is an Obsidian vault. Every top-level note (and notes in
// subfolders, except _templates and dot-folders) is a post; only notes with
// `publish: true` are built for production.

const fallbackId = (entry: string) =>
  entry
    .replace(/\.md$/, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, '-')
    .replace(/^-|-$/g, '');

const writing = defineCollection({
  loader: glob({
    base: './src/content/writing',
    pattern: ['**/*.md', '!_*/**', '!**/_*.md'],
    generateId: ({ entry, data }) =>
      typeof data.slug === 'string' && data.slug ? data.slug : `draft-${fallbackId(entry)}`,
  }),
  schema: z
    .object({
      title: z.string({ error: 'Every post needs a `title` property.' }),
      slug: z
        .string()
        .regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/, 'Use a lowercase-kebab-case `slug`, e.g. why-agents-loop.')
        .nullish(),
      date: z.coerce.date({ error: 'Every post needs a `date` property (YYYY-MM-DD).' }),
      updated: z.coerce.date().nullish(),
      description: z.string().nullish(),
      publish: z.boolean().nullish().default(false),
      toc: z.boolean().nullish(),
      // Optional external link (e.g. the project's GitHub repo), shown at the top of the post.
      link: z.url().nullish(),
    })
    .superRefine((data, ctx) => {
      if (data.publish && !data.slug) {
        ctx.addIssue({
          code: 'custom',
          path: ['slug'],
          message: `"${data.title}" has publish: true but no \`slug\`. Add one so the post gets a URL.`,
        });
      }
    }),
});

export const collections = { writing };
