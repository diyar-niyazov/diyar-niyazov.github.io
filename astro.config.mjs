// @ts-check
import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import { unified } from '@astrojs/markdown-remark';
import remarkMath from 'remark-math';
import remarkBreaks from 'remark-breaks';
import rehypeKatex from 'rehype-katex';
import remarkObsidian from './src/lib/remark-obsidian.ts';
import kittyTheme from './src/styles/shiki-theme.json' with { type: 'json' };

// https://astro.build/config
export default defineConfig({
  site: 'https://diyar-niyazov.github.io',
  trailingSlash: 'ignore',
  integrations: [sitemap()],
  // Small site: inline the CSS (no render-blocking request) and prefetch links on hover so navigation feels instant.
  build: { inlineStylesheets: 'always' },
  prefetch: { prefetchAll: true, defaultStrategy: 'hover' },
  markdown: {
    // @ts-expect-error: a TextMate theme object is accepted at runtime
    shikiConfig: { theme: kittyTheme },
    processor: unified({
      // remarkBreaks: a single new line in Obsidian is a new line on the site too, as Obsidian shows it.
      remarkPlugins: [remarkObsidian, remarkMath, remarkBreaks],
      rehypePlugins: [[rehypeKatex, { output: 'htmlAndMathml' }]],
      remarkRehype: {
        footnoteLabel: 'notes',
        footnoteLabelTagName: 'h2',
        footnoteLabelProperties: { className: ['section-heading'] },
      },
      smartypants: true,
    }),
  },
});
