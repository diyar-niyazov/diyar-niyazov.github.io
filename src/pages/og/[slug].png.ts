import type { APIContext, GetStaticPaths } from 'astro';
import { getPosts } from '../../lib/posts';
import { ogImage } from '../../lib/og';
import { site } from '../../site';

export const getStaticPaths = (async () => {
  const posts = await getPosts();
  return [
    { params: { slug: 'index' }, props: { title: site.name, subtitle: site.tagline } },
    { params: { slug: 'projects' }, props: { title: 'Projects', subtitle: site.name } },
    { params: { slug: 'writing' }, props: { title: 'Writing', subtitle: site.name } },
    ...posts.map((post) => ({ params: { slug: post.id }, props: { title: post.data.title, subtitle: site.name } })),
  ];
}) satisfies GetStaticPaths;

export async function GET({ props }: APIContext<{ title: string; subtitle: string }>) {
  const png = await ogImage(props.title, props.subtitle);
  return new Response(new Uint8Array(png), { headers: { 'Content-Type': 'image/png' } });
}
