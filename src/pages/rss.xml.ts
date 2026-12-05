import rss from '@astrojs/rss';
import type { APIContext } from 'astro';
import { getPosts, postUrl } from '../lib/posts';
import { site } from '../site';

export async function GET(context: APIContext) {
  const posts = (await getPosts()).filter((post) => post.data.publish === true);
  return rss({
    title: `${site.name}: writing`,
    description: site.description,
    site: context.site ?? site.url,
    items: posts.map((post) => ({
      title: post.data.title,
      pubDate: post.data.date,
      description: post.data.description ?? undefined,
      link: postUrl(post),
    })),
    customData: '<language>en</language>',
  });
}
