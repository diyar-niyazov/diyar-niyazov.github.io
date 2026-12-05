// Projects on the home page, in display order. Each name links to its demo page when it has one (the demo page links to the repo), otherwise to its GitHub repo.

export interface Project {
  name: string;
  description: string;
  href: string;
  /** Month and year, shown on the right. */
  date: string;
  /** Optional live demo page on this site. The name links here instead of the repo. */
  demo?: string;
}

export const projects: Project[] = [
  {
    name: 'Galaxy Maps',
    description: 'Explore the Universe - BigRed//Hacks',
    href: 'https://github.com/diyar-niyazov/GalaxyMaps',
    date: 'Oct 2026',
    demo: '/demos/galaxy-maps',
  },
  {
    name: 'Interactive 3D Cube',
    description: 'Wireframe 3D cube in Java Swing',
    href: 'https://github.com/diyar-niyazov/Interactive-3D-Cube',
    date: 'Jun 2026',
    demo: '/demos/cube',
  },
  {
    name: 'Flappy Bird Clone',
    description: 'Tap to Flap in Java Swing',
    href: 'https://github.com/diyar-niyazov/flappy-bird',
    date: 'Jun 2026',
    demo: '/demos/flappy-bird',
  },
];
