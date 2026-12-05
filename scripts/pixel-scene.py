"""Pixel-art footer scene: four time-of-day backgrounds + animated foreground sprite sheets.

Everything is drawn on one 345×80 logical-pixel grid and shown at exactly 2× on the site
(image-rendering: pixelated), so every pixel is a real, square 2×2 block.

Writes:
  public/scene/tile-{night,dawn,day,dusk}.png 340×80 seamless landscape strips (repeated across the page)
  public/scene/sky-{night,dawn,day,dusk}.png  345×80 glow / sun / moon, pinned behind the penguin
  public/scene/front.png                      345×80 ice hole + tackle box, pinned in front
  public/scene/fg-idle.png                    idle loop, frames side by side (345·N × 80)
  src/data/scene.json                         sizes, frame counts, where the penguin's head is
  src/assets/scene-still.png                  night still at 2×, used in the social preview cards

Foreground: if art/tux-frames/ has frames (idle-01..16; 345×80, transparent),
they are used as-is. Otherwise the built-in penguin below is drawn.

Run:  python3 scripts/pixel-scene.py   (needs Pillow: pip install pillow)
Preview frames at 6× with:  python3 scripts/pixel-scene.py --preview /tmp/scene
"""

import json
import math
import sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
W, H = 345, 80
OX = 105          # the foreground cluster (hole, penguin, box) sits this far from the left
ICE_Y = 73

PAL = {
    'K': (0x13, 0x13, 0x18),   # page background / dark fill
    'I': (0x1c, 0x1c, 0x24),   # mountain fill, ice block
    'B': (0x2e, 0x2f, 0x42),   # deep lavender (sky dither)
    'D': (0x46, 0x46, 0x4f),   # dim outlines
    'M': (0x8e, 0x8c, 0x98),   # mid grey
    'S': (0xc7, 0xc5, 0xd0),   # light grey
    'W': (0xe4, 0xe1, 0xe9),   # off-white
    'L': (0xbf, 0xc2, 0xff),   # lavender
    'V': (0xa3, 0xa6, 0xec),   # deeper periwinkle (ice in shadow, reflections)
    'H': (0xd8, 0xda, 0xff),   # pale frost (ice highlights)
    'C': (0x7f, 0x83, 0xcf),   # crack core
    'P': (0xe8, 0xb9, 0xd5),   # pink
    'E': (0xff, 0xd8, 0xed),   # pale peach-pink
    'G': (0x78, 0x82, 0x94),   # slate (day cloud base)
    'N': (0xa2, 0xab, 0xba),   # pale slate
    'Y': (0xcd, 0xd3, 0xdd),   # cloud grey
}

BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


# ----------------------------------------------------------------------------- helpers
class Canvas(dict):
    """{(x, y): color char}. Later writes win."""

    def __init__(self, w=W, h=H):
        super().__init__()
        self.w, self.h = w, h

    def put(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h and c not in ('.', ' '):
            self[(x, y)] = c

    def sprite(self, rows, x0, y0):
        for j, row in enumerate(rows):
            for i, c in enumerate(row):
                self.put(x0 + i, y0 + j, c)

    def run(self, y, x0, x1, c):
        for x in range(x0, x1 + 1):
            self.put(x, y, c)


def ell(cx, cy, rx, ry):
    out = set()
    for y in range(int(cy - ry) - 1, int(cy + ry) + 2):
        for x in range(int(cx - rx) - 1, int(cx + rx) + 2):
            if ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 <= 1:
                out.add((x, y))
    return out


def edge(mask):
    return {p for p in mask if any((p[0] + dx, p[1] + dy) not in mask for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}


def line(x0, y0, x1, y1):
    pts, dx, dy = [], abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        pts.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return pts
        e2 = 2 * err
        if e2 >= dy:
            err += dy; x0 += sx
        if e2 <= dx:
            err += dx; y0 += sy


def polyline(pts):
    out = []
    for a, b in zip(pts, pts[1:]):
        seg = line(*a, *b)
        out += seg if not out else seg[1:]
    return out


def bezier(p0, p1, p2):
    """A clean 1px stepped curve (no doubled corners)."""
    pts = []
    for i in range(401):
        t = i / 400
        q = (round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]),
             round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]))
        if not pts or pts[-1] != q:
            pts.append(q)
    thin = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, c = thin[-1], pts[i + 1]
        if abs(a[0] - c[0]) <= 1 and abs(a[1] - c[1]) <= 1:
            continue
        thin.append(pts[i])
    thin.append(pts[-1])
    return thin


def dither(cv, color, density, x0=0, x1=W - 1, y0=0, y1=H - 1):
    """Ordered (Bayer) dithering: density(x, y) in 0..1 decides which pixels light up."""
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if density(x, y) * 16 > BAYER[y % 4][x % 4] + 0.5:
                cv.put(x, y, color)


def edge_fade(x):
    """Fade dithered sky towards the scene's left and right edges."""
    return min(1.0, x / 40, (W - 1 - x) / 24)


# ----------------------------------------------------------------------------- background
# The footer spans the full page width. Its background has three layers:
#   tile   a seamless strip (sky haze, stars, clouds, mountains, lake, ice line), repeated
#          sideways from the right edge so it always fills the width with no gaps
#   sky    pinned to the right with the penguin: glow, sun or moon, light on the ice
#   front  pinned to the right: the ice hole and the tackle box
# TILE_W is a multiple of 4 (the dither pattern) and 10 (the far-shore pattern), so the
# repeats join without a seam.
TILE_W = 340
RIDGE = [(0, 48), (10, 44), (18, 47), (34, 33), (42, 38), (48, 36), (62, 48), (70, 44), (84, 52),
         (96, 46), (110, 40), (118, 43), (132, 30), (140, 35), (146, 33), (160, 45), (170, 41),
         (186, 50), (200, 44), (214, 36), (222, 40), (236, 48), (250, 42), (262, 47), (276, 38),
         (290, 44), (304, 36), (318, 43), (330, 45), (340, 48)]          # ends where it starts: seamless
PEAKS = [(34, 33), (132, 30), (214, 36), (304, 36), (276, 38)]


FAR_RIDGE = [(0, 40), (16, 34), (28, 37), (46, 26), (58, 31), (72, 28), (90, 38), (104, 33), (124, 22),
             (136, 27), (152, 24), (170, 35), (188, 30), (206, 25), (220, 31), (240, 29), (258, 36), (272, 27),
             (292, 33), (312, 26), (328, 34), (340, 40)]                   # also seamless
PINES = [12, 27, 80, 93, 101, 178, 191, 246, 259, 300, 334]


def ridge_top(ridge_pts):
    top = {}
    for x, y in polyline(ridge_pts):
        top[x % TILE_W] = min(top.get(x % TILE_W, 99), y)
    return top


def range_fill(cv, ridge_pts, shadow, lit, rim, shade, bottom=57, glow=None):
    """A mountain range with a lit side (slopes facing the moon, upper right) and a shadow side.
    Solid fills only: a stepped crest band on lit slopes, a 1px rim, no dither."""
    top = ridge_top(ridge_pts)
    for x, y0 in top.items():
        slope = top[(x + 2) % TILE_W] - top[(x - 2) % TILE_W]      # > 0: descending to the right, so lit
        is_lit = slope > 0
        for y in range(y0 + 1, bottom):
            d = y - y0
            if is_lit:
                c = glow if (glow and d <= 2 + min(abs(slope), 4) // 2) else lit
            else:
                c = shadow
            cv.put(x, y, c)
        cv.put(x, y0, rim if is_lit else shade)


def pine(cv, x, base=56, tall=False, snow=False, color='K'):
    rows = ['..K..', '.KKK.', '..K..', '.KKK.', 'KKKKK', '..K..'] if not tall else \
           ['..K..', '.KKK.', '..K..', '.KKK.', '..K..', 'KKKKK', '..K..']
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch != '.':
                cv.put((x - 2 + i) % TILE_W, base - len(rows) + 1 + j, color)
    if snow:                                                         # a dusting on the upper boughs
        cv.put(x % TILE_W, base - len(rows) + 1, 'V')
        cv.put((x - 1) % TILE_W, base - len(rows) + 2, 'V')


SCHEME = {   # shadow, lit, rim, outline, glow for the near range; far-range fill and edge
    'night': dict(near=('I', 'B', 'V', 'D', 'C'), far=('B', 'B', 'C', 'B')),
    'dawn':  dict(near=('I', 'B', 'V', 'D', 'C'), far=('B', 'B', 'C', 'B')),
    'dusk':  dict(near=('I', 'B', 'V', 'D', 'C'), far=('B', 'B', 'C', 'B')),
    'day':   dict(near=('I', 'B', 'V', 'D', 'C'), far=('B', 'B', 'C', 'B')),
}


FOG = {'night': ('B', 'C'), 'dawn': ('B', 'C'), 'dusk': ('B', 'C'), 'day': ('B', 'C')}


def fog(cv, time):
    """Two solid fog bands with wavy tops where the mountains sink into the shore."""
    lo, hi = FOG[time]
    for x in range(TILE_W):
        t1 = 47 + wobble(x + 40, 1, 1)
        t2 = 52 + wobble(x + 130, 1, 0)
        for y in range(t1, 57):
            cv.put(x, y, lo if y < t2 else hi)


def mountains(cv, time='night'):
    sc = SCHEME[time]
    fs, fl, fr, fh = sc['far']
    range_fill(cv, FAR_RIDGE, fs, fl, fr, fh)                        # far range
    sh, li, rim, ol, gl = sc['near']
    range_fill(cv, RIDGE, sh, li, rim, ol, glow=gl)                  # near range
    stroke = 'C'
    for (px, py) in PEAKS:                                           # a lit ridge line down each tall peak
        for (x, y) in line(px + 1, py + 3, px + 10, py + 17):
            cv.put(x % TILE_W, y, stroke if (x + y) % 3 else li)
        for (x, y) in line(px + 2, py + 5, px + 5, py + 13):
            cv.put(x % TILE_W, y, li)
    fog(cv, time)
    for (px, py) in PEAKS:                                           # snow caps: jagged, lit on the right
        for k, half in enumerate((1, 2, 3, 4)):
            for dx in range(-half, half + 1):
                if k == 3 and (dx + px) % 2:
                    continue
                cv.put(px + dx, py + k, 'H' if dx >= 0 else 'L')
    for i, x in enumerate(PINES):                                    # pines along the far shore
        pine(cv, x, tall=i % 3 == 0, snow=i % 2 == 0, color='K')
    for x in range(TILE_W):                                          # snowy bank where the shore meets the ice
        top = 55 + (1 if (x // 6) % 3 == 0 else 0)
        for y in range(top, 57):
            cv.put(x, y, 'V')


ICE_TOP = 57   # the ice sheet runs from the far shore down to the bottom edge
TILE_PEAKS = [34, 132, 214, 304, 276]


def wobble(x, a, b):
    """A gentle seamless wave for band edges (whole periods per 340-px tile)."""
    return round(a * math.sin(2 * math.pi * 3 * x / TILE_W) + b * math.sin(2 * math.pi * 7 * x / TILE_W + 1))


# Cracks as polylines, kept out of x 215-262 (the hole) and the tackle box. Far ones are short and shallow;
# near ones are long and fork. The light is the moon, upper right, so each crack's lit edge is its lower right.
ICE_CRACKS = [
    [(24, 70), (31, 72), (38, 71), (47, 74), (55, 73)], [(38, 71), (41, 75), (45, 77)],
    [(126, 69), (133, 71), (141, 70), (150, 73)], [(133, 71), (131, 75), (134, 78)],
    [(268, 74), (276, 76), (284, 75), (293, 78)],
    [(176, 71), (183, 73), (190, 72)],
    [(60, 62), (65, 63), (70, 62)], [(170, 60), (175, 61), (181, 60)], [(296, 63), (301, 64), (306, 63)],
]
# Long, thin sheen streaks, shorter the further away.
SHEEN = [(10, 63, 3), (88, 60, 4), (176, 64, 4), (232, 62, 3), (300, 60, 3),
         (30, 67, 7), (104, 68, 6), (160, 69, 8), (250, 67, 7), (322, 66, 5),
         (8, 76, 12), (72, 77, 14), (112, 76, 10), (180, 78, 13), (262, 77, 12)]
DRIFTS = [(40, 75), (156, 76), (282, 72)]
DRIFT = ['..HHH..', '.HHWHH.', 'HHHHHHH']
SPARKLES = [(20, 66), (110, 72), (168, 62), (258, 62), (288, 70), (62, 74)]


def lake_and_ice(cv, time='night', f=0):
    for y in range(ICE_TOP, cv.h):                                  # base: the lavender of the hole's rim
        cv.run(y, 0, cv.w - 1, 'L')
    for x in range(cv.w):
        deep = 61 + wobble(x, 1, 1)                                  # deeper periwinkle under the far shore
        for y in range(ICE_TOP, deep):
            cv.put(x, y, 'V')
        cv.put(x, deep, 'V')
        bright = 73 + wobble(x + 90, 1, 1)                           # frost-bright foreground
        cv.put(x, bright, 'H' if x % 2 else 'L')
        for y in range(bright + 1, cv.h):
            cv.put(x, y, 'H')
    for px_ in TILE_PEAKS:                                           # the peaks, mirrored and squashed
        for dx in range(-8, 9):
            for dy in range(max(0, (8 - abs(dx)) // 3)):
                if (dx + dy) % 2 == 0:
                    cv.put((px_ + dx) % TILE_W, 62 + dy, 'V')
    for x, y, n in SHEEN:
        for i in range(n):
            cv.put(x + i, y, 'H')
    for x, y in DRIFTS:
        cv.sprite(DRIFT, x, y)
    for pts in ICE_CRACKS:
        line_pts = polyline(pts)
        far = pts[0][1] < 66
        for k, (cx_, cy_) in enumerate(line_pts):
            cv.put(cx_, cy_, 'V' if far else 'C')
            if not far and k % 3 != 1:
                cv.put(cx_ + 1, cy_ + 1, 'H')                        # lit edge, lower right
    if time != 'day':
        for k, (x, y) in enumerate(SPARKLES):                        # sparkles twinkle with the tile animation
            phase = (f + k * 5) % 12
            if phase < 2:
                cv.put(x, y, 'W')
            elif phase == 2:
                cv.sprite(['.W.', 'WWW', '.W.'], x - 1, y - 1)
            elif phase == 3:
                cv.put(x, y, 'H')


def ice_hole(cv):
    cx, cy = OX + 132.5, 74.0
    for p in edge(ell(cx, cy, 16.8, 4.4)):
        if abs(p[0] + 0.5 - cx) < 13 and (p[0] // 3) % 2 == 0:
            cv.put(*p, 'C')
    for p in edge(ell(cx, cy, 14.6, 3.6)):
        if abs(p[0] + 0.5 - cx) > 4 or p[1] > cy:
            cv.put(*p, 'M')
    rim = ell(cx, cy, 12.4, 2.7)
    for p in rim:
        cv.put(*p, 'K')
    for p in edge(rim):
        cv.put(*p, 'L')
    for x, y, n in [(OX + 110, 72, 3), (OX + 153, 72, 2), (OX + 114, 77, 2), (OX + 150, 77, 3)]:
        for i in range(n):
            cv.put(x + i, y, 'C')


def tackle_box(cv):
    cv.sprite([
        '........LLLLLLL........',
        '........L.....L........',
        '.LLLLLLLLLLLLLLLLLLLLL.',
        'LKKKKKKKKKKKKKKKKKKKKKL',
        'LKDKDKDKDKDKDKDKDKDKDKL',
        'LLLLLLLLLLSSSLLLLLLLLLL',
        '.LKKKKKKKKKSKKKKKKKKKL.',
        '.LLLLLLLLLSSSLLLLLLLLL.',
        '.LKKKKKKKKKKKKKKKKKKKL.',
        '.LKKKKKKKKKKKKKKKKKKKL.',
        '.LKMMMMMMMMMMMMMMMMMKL.',
        '.LKKKKKKKKKKKKKKKKKKKL.',
        '.LKKKKKKKKKKKKKKKKKKKL.',
        '.LKKKKKKKKKKKKKKKKKKKL.',
        '.LKKKKKKKKKKKKKKKKKKKL.',
        '.LLLLLLLLLLLLLLLLLLLLL.',
    ], OX + 207, 57)
    cv.run(73, OX + 208, OX + 229, 'V')                              # its shadow on the ice
    cv.run(74, OX + 210, OX + 227, 'V')


def star(cv, x, y, big=False, color='S'):
    if big:
        cv.sprite(['.D.', 'D' + color + 'D', '.D.'], x - 1, y - 1)
    else:
        cv.put(x, y, color)


def moon(cv, cx, cy, color='L'):
    for p in ell(cx, cy, 4.6, 4.6) - ell(cx + 2.3, cy - 1.2, 4.0, 4.1):
        cv.put(*p, color)


def sun(cv, cx, cy, r, rays=True):
    disc = ell(cx, cy, r, r)
    for p in disc:
        cv.put(*p, 'W')
    for p in edge(disc):
        cv.put(*p, 'E')
    if rays:
        for a in range(0, 360, 45):
            t = math.radians(a)
            for d in (r + 2, r + 3):
                cv.put(round(cx - 0.5 + d * math.cos(t)), round(cy - 0.5 + d * math.sin(t)), 'P')


TILE_FRAMES = 12          # landscape strip animation (twinkling stars), 4 fps
SKY_FRAMES = 8            # pinned sky animation (aurora, light on the ice), 4 fps

# (x, y, size) — size 0 tiny, 1 small, 2 bright (can flare into a little cross)
STAR_FIELD = [(20, 14, 2), (40, 5, 0), (58, 6, 1), (75, 19, 0), (96, 7, 2), (118, 13, 0), (150, 20, 1),
              (163, 3, 0), (178, 9, 1), (204, 15, 0), (226, 16, 2), (240, 5, 0), (252, 4, 1), (272, 11, 0),
              (290, 18, 0), (306, 22, 1), (322, 8, 0), (334, 16, 0), (88, 24, 0), (134, 16, 0)]
STARS_BY_TIME = {'night': STAR_FIELD, 'dawn': STAR_FIELD[::5], 'dusk': STAR_FIELD[::3], 'day': []}


def twinkle(cv, x, y, size, f, i, dim=False):
    """Each star has its own phase; brightness steps through palette colors, never blends."""
    phase = (f + i * 5) % TILE_FRAMES
    levels = ['D', 'M', 'S', 'W'] if not dim else ['D', 'D', 'M', 'M']
    base = min(size + 1, 3)
    if phase in (0, 1):
        lvl = base - 1 - phase                     # dimming
    elif phase == 6 and size == 2:
        lvl = 3                                    # flare
    elif phase == 7 and size == 2:
        lvl = base
    else:
        lvl = base
    lvl = max(0, min(3, lvl))
    c = levels[lvl]
    cv.put(x, y, c)
    if size == 2 and phase == 6 and not dim:       # flare: a tiny cross
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cv.put(x + dx, y + dy, 'L')
    elif size == 2 and not dim:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cv.put(x + dx, y + dy, 'D')


def tile(time, f=0):
    """One frame of the repeating landscape strip."""
    cv = Canvas(TILE_W)
    for x in range(TILE_W):                                          # solid stepped sky bands, wavy edges
        if time == 'day':
            bands = []                                                   # day: the cloud layers paint the whole sky
        elif time == 'night':
            bands = [(24, 'I'), (46, 'B')]
        else:
            bands = []                                               # dawn/dusk: the sky layer paints the glow
        for y0, c in bands:
            for y in range(0 if y0 == 0 else y0 + wobble(x, 1, 1), 57):
                cv.put(x, y, c)
    for i, (x, y, size) in enumerate(STARS_BY_TIME[time]):
        twinkle(cv, x, y, size, f, i, dim=time != 'night')
    mountains(cv, time)
    lake_and_ice(cv, time, f)
    return cv


def aurora(cv, f):
    """A lavender curtain behind the mountains: solid stepped bands that ripple frame to frame."""
    for x in range(W):
        wave = math.sin(x / 23 + f * math.pi / 4) * 4 + math.sin(x / 9 - f * math.pi / 2) * 1.5
        top = int(12 + wave)
        reach = edge_fade(x) * max(0, 1 - abs(x - 150) / 170)
        if reach < 0.08:
            continue
        for y in range(top, top + int(reach * 26)):
            cv.put(x, y, 'B')
        if reach > 0.2:
            for y in range(top + 1, top + 2 + int(reach * 10)):
                cv.put(x, y, 'C')
        if reach > 0.3:
            cv.put(x, top, 'L' if (x + f) % 5 else 'S')            # bright curtain edge


def glints(cv, spans, f, colors=('P', 'E')):
    for k, (x, y, n) in enumerate(spans):
        shift = (f + k) % 3 - 1                    # shimmer a pixel left/right
        for i in range(n):
            if (i + f + k) % 4:                    # broken, sparkling
                cv.put(x + i + shift, y, colors[0] if (i + k + f) % 3 else colors[1])


def moon_halo(cv, cx, cy):
    for p in edge(ell(cx, cy, 8.5, 8.5)):
        if (p[0] + p[1]) % 2 == 0:
            cv.put(*p, 'B')


def glint_layer(time, f=0):
    """The sun's reflection on the ice (dawn, dusk): its own layer, drawn above the ice sheet."""
    cv = Canvas()
    sun_x = {'dawn': 110, 'dusk': 196}.get(time)
    if sun_x is None:
        return cv
    # a warm blush on the ice under the sun, then white glints that shimmer
    dither(cv, 'P', lambda x, y: max(0, 1 - ((x - sun_x) / 26) ** 2 - ((y - 69) / 11) ** 2) * 0.7, y0=ICE_TOP, y1=H - 1)
    if time == 'dawn':
        spans = [(sun_x - 2, 61, 4), (sun_x + 4, 64, 3), (sun_x - 8, 67, 5), (sun_x + 6, 70, 3), (sun_x - 1, 73, 5), (sun_x + 3, 77, 4)]
    else:
        spans = [(sun_x - 6, 61, 5), (sun_x + 2, 64, 3), (sun_x - 10, 67, 6), (sun_x + 8, 70, 3), (sun_x - 2, 73, 5), (sun_x + 1, 77, 5)]
    glints(cv, spans, f, colors=('W', 'E'))
    return cv


def sky(time, f=0):
    """One frame of the sky pinned behind the penguin: glow, sun or moon, light on the ice."""
    cv = Canvas()
    if time == 'night':
        aurora(cv, f)
        moon_halo(cv, OX + 220.5, 9.5)
        moon(cv, OX + 220.5, 9.5)
    elif time == 'dawn':
        for cx, cy, rx, ry, c in ((110, 34, 84, 26, 'I'), (110, 34, 66, 20, 'B'), (110, 34, 46, 14, 'P'), (110, 34, 26, 8, 'E')):
            for (x, y) in ell(cx, cy, rx, ry):
                if y <= 56:
                    cv.put(x, y, c)
        sun(cv, 110, 24, 6, rays=False)
        moon(cv, OX + 220.5, 9.5, color='M')
    elif time == 'day':
        pass                                       # no sun: just the mist layers
    elif time == 'dusk':
        for cx, cy, rx, ry, c in ((196, 34, 92, 26, 'I'), (196, 34, 72, 20, 'B'), (196, 34, 50, 14, 'P'), (196, 34, 28, 8, 'E')):
            for (x, y) in ell(cx, cy, rx, ry):
                if y <= 56:
                    cv.put(x, y, c)
        sun(cv, 196, 24, 7, rays=False)
        moon(cv, OX + 220.5, 9.5, color='M')          # same spot as the night and dawn moons
    return cv


import random


def mist_band(cv, centre, thick, color, phase):
    """A soft wavy ribbon of mist: thick in places, thinning to nothing in others (seamless across the tile)."""
    for x in range(TILE_W):
        t = thick * (0.55 + 0.45 * math.sin(2 * math.pi * 2 * x / TILE_W + phase))
        h = int(t + 0.5 * math.sin(2 * math.pi * 5 * x / TILE_W + phase * 2))
        if h < 1:
            continue
        mid = centre + wobble(x + phase * 30, 2, 1)
        for y in range(mid - h // 2, mid - h // 2 + h):
            cv.put(x, y, color)


def clouds():
    """Near mist (day): a thin, slightly lighter haze that drifts quickly."""
    cv = Canvas(TILE_W)
    mist_band(cv, 30, 8, 'B', 1.0)
    mist_band(cv, 40, 5, 'D', 3.5)
    return cv


def clouds_far():
    """Far mist (day): faint, higher and slower."""
    cv = Canvas(TILE_W)
    mist_band(cv, 14, 8, 'B', 0.4)
    mist_band(cv, 23, 7, 'B', 2.2)
    return cv


METEOR_FRAMES = 8


def meteor(f):
    """Frame f of a shooting star (frame 0 is empty)."""
    cv = Canvas()
    if f == 0:
        return cv
    hx, hy = 150 - f * 9, 4 + f * 3                  # head moves down-left
    tail = ['W', 'L', 'S', 'M', 'M', 'D', 'D']
    for k, c in enumerate(tail[: min(len(tail), 2 + f)]):
        cv.put(hx + k * 3 // 1, hy - k, c)
        cv.put(hx + k * 3 + 1, hy - k, c if k else 'L')
        cv.put(hx + k * 3 + 2, hy - k, c)
    if f == METEOR_FRAMES - 1:                        # fades out
        for (x, y) in list(cv):
            cv[(x, y)] = 'D'
    return cv


def front():
    """Pinned in front of the landscape: the ice hole and the tackle box."""
    cv = Canvas()
    ice_hole(cv)
    tackle_box(cv)
    return cv


def to_tile_image(cv):
    img = Image.new('RGBA', (cv.w, H), (0, 0, 0, 0))
    px = img.load()
    for (x, y), c in cv.items():
        px[x, y] = PAL[c] + (255,)
    return img


def vsheet(images):
    """Frames stacked top to bottom (so the landscape can still repeat sideways)."""
    out = Image.new('RGBA', (images[0].width, H * len(images)), (0, 0, 0, 0))
    for i, img in enumerate(images):
        out.paste(img, (0, i * H))
    return out


def compose(width, sky_img, tile_img, front_img, fg_img, glint_img=None):
    """What the footer shows at a given logical width: tiles repeat leftwards from the right edge."""
    out = Image.new('RGBA', (width, H), PAL['K'] + (255,))
    right = Image.new('RGBA', (width, H), (0, 0, 0, 0))
    right.alpha_composite(sky_img, (width - W, 0)) if width >= W else right.alpha_composite(sky_img.crop((W - width, 0, W, H)))
    out.alpha_composite(right)
    x = width - TILE_W
    while x > -TILE_W:
        out.alpha_composite(tile_img, (x, 0)) if x >= 0 else out.alpha_composite(tile_img.crop((-x, 0, TILE_W, H)), (0, 0))
        x -= TILE_W
    for img in ((glint_img,) if glint_img else ()) + (front_img, fg_img):
        layer = Image.new('RGBA', (width, H), (0, 0, 0, 0))
        layer.alpha_composite(img, (width - W, 0)) if width >= W else layer.alpha_composite(img.crop((W - width, 0, W, H)))
        out.alpha_composite(layer)
    return out


# ----------------------------------------------------------------------------- the penguin
# Drawn in the cluster's own 240-wide space; X0 is where his sprite starts (cluster x = 158).
P0 = OX + 158

SIL = {31: (10, 36), **{y: (9, 37) for y in range(32, 41)}, 41: (10, 36), **{y: (10, 36) for y in range(42, 48)},
       48: (9, 37), 49: (9, 38), 50: (8, 38), 51: (7, 39), 52: (7, 39), 53: (6, 40), 54: (6, 40), 55: (5, 41),
       56: (5, 41), **{y: (4, 42) for y in range(57, 66)}, 66: (5, 41), 67: (5, 41), 68: (6, 40), 69: (7, 39),
       70: (9, 37)}
BELLY = {48: (13, 25), 49: (11, 27), 50: (10, 28), 51: (9, 29), 52: (9, 30), 53: (8, 30), 54: (8, 31),
         55: (7, 31), 56: (7, 32), **{y: (6, 32) for y in range(57, 64)}, 64: (6, 31), 65: (7, 31), 66: (7, 30),
         67: (8, 29), 68: (9, 28), 69: (11, 26)}

EYES = {
    'open': (['.WWW.', 'WWWWW', 'WKKWW', 'WKKWW', 'WWWWW', '.WWW.'],
             ['.WW.', 'WWWW', 'WKKW', 'WKKW', 'WWWW', '.WW.']),
    'wide': (['.WWW.', 'WWWWW', 'WWKKW', 'WWKKW', 'WWWWW', '.WWW.'],
             ['.WW.', 'WWWW', 'WKKW', 'WKKW', 'WWWW', '.WW.']),
    'closed': (['.....', '.....', '.....', 'MWWWM', '.MMM.', '.....'],
               ['....', '....', '....', 'MWWM', '.MM.', '....']),
    'happy': (['.....', '.WWW.', 'WW.WW', 'W...W', '.....', '.....'],
              ['....', '.WW.', 'W..W', 'W..W', '....', '....']),
}


def penguin(cv, eyes='open', pom=0, fringe=0, flipper_up=0):
    def put(c, y, ch):
        cv.put(P0 + c, y, ch)

    def run(y, a, b, ch):
        for c in range(a, b + 1):
            put(c, y, ch)

    def spr(rows, c0, y0):
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch != '.':
                    put(c0 + i, y0 + j, ch)

    # body + thin lavender outline
    for y, (a, b) in SIL.items():
        run(y, a, b, 'K')
    for y, (a, b) in SIL.items():
        put(a, y, 'L'); put(b, y, 'L')
        for ny in (y - 1, y + 1):
            if ny in SIL:
                na, nb = SIL[ny]
                for c in range(a, na):
                    put(c, y, 'L')
                for c in range(nb + 1, b + 1):
                    put(c, y, 'L')
            else:
                run(y, a, b, 'L')
    # belly with soft shading on the side turned away
    for y, (a, b) in BELLY.items():
        run(y, a, b, 'W')
        put(b, y, 'S')
        if y >= 57:
            put(b - 1, y, 'S')
        if y >= 61:
            put(b, y, 'M')
        if y >= 66:
            put(a, y, 'S')
    run(69, 13, 24, 'S'); run(68, 12, 14, 'S')
    # eyes (near one bigger), looking left at the hole
    near, far = EYES[eyes]
    spr(near, 13, 32)
    spr(far, 19, 32)
    if eyes == 'open':
        put(15, 34, 'S'); put(21, 34, 'S')
    # small beak pointing left, mouth turning up into a smile
    spr(['...SSSSSS...', '.SSWWWWWWSS.', 'MDDDDDDDDDD.', '.MSSSSSSSM..', '...MMMMM....'], 4, 38)
    put(15, 39, 'D')
    # scarf
    for y, ch in {43: 'M', 44: 'L', 45: 'W', 46: 'L', 47: 'M'}.items():
        a, b = (10, 36) if y in (43, 47) else (9, 37)
        run(y, a, b, ch)
        put(a, y, 'D' if y in (43, 47) else 'M'); put(b, y, 'D' if y in (43, 47) else 'M')
    for c in range(11, 36, 3):
        put(c, 45, 'S')
    end = ['MLLLLM', '.LLLLM', '.WWWWM', '.WSWWM', '.LLLLM', '.LLLLM', '.WWWWM', '.WWSWM']
    spr(end, 27, 47)
    spr(['.L.L.L', 'L.L.L.'][fringe], 27, 55)
    put(27, 42, 'M'); run(42, 28, 31, 'L'); put(32, 42, 'M')
    # front flipper holding the rod (raised a pixel while reeling)
    front = {49: (8, 10), 50: (8, 11), 51: (9, 12), 52: (9, 13), 53: (10, 14), 54: (11, 15), 55: (12, 15), 56: (13, 15)}
    for y, (a, b) in front.items():
        yy = y - flipper_up
        run(yy, a, b, 'K'); put(b, yy, 'L')
        if y >= 52:
            put(a, yy, 'L')
    put(14, 57 - flipper_up, 'L'); put(13, 57 - flipper_up, 'L')
    # back flipper: inner contour
    for c, y in [(36, 50), (36, 51), (37, 52), (37, 53), (37, 54), (38, 55), (38, 56), (38, 57), (38, 58),
                 (39, 59), (39, 60), (39, 61), (40, 62), (41, 63), (41, 64), (41, 65)]:
        put(c, y, 'D')
    # feet
    for y, c0, row in [(70, 4, '..LSSSSSSL'), (71, 1, '.LSSSSSSSSSSL'), (72, 0, 'LSMSSMSSMSSSSL'),
                       (70, 26, 'LSSSSSSL..'), (71, 25, 'LSSSSSSSSSSL.'), (72, 25, 'LSSSSMSSMSSMSL')]:
        spr([row], c0, y)
    # knitted beanie
    dome = {14: (18, 28), 15: (15, 31), 16: (13, 33), 17: (12, 34), 18: (11, 35), 19: (10, 36), 20: (10, 36),
            **{y: (9, 37) for y in range(21, 26)}}
    for y, (a, b) in dome.items():
        run(y, a, b, 'L')
        put(a, y, 'M'); put(b, y, 'M')
        prev = dome.get(y - 1)
        if prev is None:
            run(y, a, b, 'M')
        else:
            for c in range(a, prev[0]):
                put(c, y, 'M')
            for c in range(prev[1] + 1, b + 1):
                put(c, y, 'M')
    for y in (16, 21, 24):
        a, b = dome[y]
        for c in range(a + 2, b - 1, 3):
            put(c + (y % 2), y, 'S')
    for c in range(11, 36):
        put(c, 18, 'W' if c % 2 else 'S')
    for c in range(10, 37):
        put(c, 19, 'S' if c % 2 else 'M')
    for c in range(10, 37):
        put(c, 22, 'W' if c % 2 == 0 else 'L')
    for c, y in [(11, 18), (35, 18), (10, 19), (36, 19), (9, 22), (37, 22)]:
        put(c, y, 'M')
    for y in range(26, 31):
        a, b = (9, 37) if y in (26, 30) else (8, 38)
        for c in range(a, b + 1):
            light = ((c - 8) // 2) % 2 == 0
            ch = 'W' if light else 'M'
            if y == 26:
                ch = 'S' if light else 'M'
            if y == 30:
                ch = 'S' if light else 'D'
            put(c, y, ch)
        put(a, y, 'M'); put(b, y, 'M')
    # pom-pom (sways a pixel)
    spr(['..SWS..', '.SWWWS.', 'SWMWWWS', 'SWWWMWS', '.SWWWS.', '..MSM..'], 20 + pom, 9)


HEAD = {'x': P0 + 23, 'hatTop': 9}


# ----------------------------------------------------------------------------- rod, line, bobber, fish
LINE_X = OX + 133
WATER_Y = 72


def rod(cv, tip_dy=0, bobber_dy=0, bobber=True, fish_y=None, fish_dx=0):
    tip = (LINE_X, 36 + tip_dy)
    for p in bezier((OX + 170, 53), (OX + 152, 35 + round(tip_dy * 0.6)), tip):
        cv.put(*p, 'M')
    cv.put(*tip, 'L')
    cv.sprite(['SS', 'MS'], OX + 164, 46)                   # reel
    if fish_y is not None:
        # taut line straight down to the fish's mouth
        for y in range(tip[1] + 1, fish_y):
            cv.put(LINE_X + (fish_dx if y > fish_y - 4 else 0), y, 'L')
        fish = ['.L.', 'LWL', 'LSL', 'LSL', 'LML', '.L.', 'L.L']
        for j, row in enumerate(fish):
            for i, ch in enumerate(row):
                if fish_y + j < WATER_Y:                     # below the waterline he's still in the hole
                    cv.put(LINE_X - 1 + fish_dx + i, fish_y + j, ch)
        return
    bob_top = 67 + bobber_dy
    for y in range(tip[1] + 1, bob_top if bobber else WATER_Y):
        cv.put(LINE_X, y, 'L')
    if bobber:
        cv.sprite(['.W.', 'LLL', '.L.'], LINE_X - 1, bob_top)


def ripple(cv, stage):
    rings = {
        1: [(-2, 0, 'L'), (2, 0, 'L')],
        2: [(-4, 0, 'L'), (4, 0, 'L'), (-2, -1, 'M'), (2, -1, 'M')],
        3: [(-6, 0, 'M'), (6, 0, 'M'), (-4, -1, 'L'), (4, -1, 'L'), (0, -2, 'W')],
        4: [(-7, 0, 'D'), (7, 0, 'D'), (-5, 0, 'M'), (5, 0, 'M')],
    }[stage]
    for dx, dy, c in rings:
        cv.put(LINE_X + dx, WATER_Y + dy, c)


# ----------------------------------------------------------------------------- frames
def idle_frames():
    frames = []
    for f in range(24):
        cv = Canvas()
        dip = {4: 1, 5: 1, 13: 1, 14: 2, 15: 1}.get(f, 0)
        rod(cv, tip_dy=dip, bobber_dy=dip)
        if dip == 2:
            ripple(cv, 1)
        penguin(cv, eyes='closed' if f in (19, 20) else 'open', pom=1 if 8 <= f < 16 else 0, fringe=(f // 4) % 2)
        frames.append(cv)
    return frames


def catch_frames():
    seq = [
        # (rod tip dy, bobber, fish top y, fish dx, eyes, ripple, flipper up)
        dict(tip=2, bob=2, eyes='wide', ripple=1),
        dict(tip=3, bob=None, eyes='wide', ripple=2),
        dict(tip=-2, fish=66, eyes='wide', ripple=3, up=1),
        dict(tip=-4, fish=58, eyes='wide', ripple=4, up=1),
        dict(tip=-5, fish=52, eyes='happy', up=1),
        dict(tip=-5, fish=52, dx=-1, eyes='happy', up=1),
        dict(tip=-5, fish=52, dx=1, eyes='happy', up=1),
        dict(tip=-5, fish=52, dx=-1, eyes='happy', up=1),
        dict(tip=-5, fish=52, dx=1, eyes='happy', up=1),
        dict(tip=-5, fish=52, eyes='happy', up=1),
        dict(tip=-3, fish=58, eyes='open', up=1),
        dict(tip=-1, fish=64, eyes='open'),
        dict(tip=0, fish=70, eyes='open', ripple=3),
        dict(tip=0, bob=0, eyes='happy', ripple=2),
        dict(tip=0, bob=0, eyes='happy', ripple=1),
        dict(tip=0, bob=0, eyes='open'),
    ]
    frames = []
    for s in seq:
        cv = Canvas()
        if 'fish' in s:
            rod(cv, tip_dy=s['tip'], fish_y=s['fish'], fish_dx=s.get('dx', 0))
        else:
            rod(cv, tip_dy=s['tip'], bobber_dy=s.get('bob') or 0, bobber=s.get('bob') is not None)
        if s.get('ripple'):
            ripple(cv, s['ripple'])
        penguin(cv, eyes=s['eyes'], flipper_up=s.get('up', 0))
        frames.append(cv)
    return frames


# ----------------------------------------------------------------------------- output
def to_image(cv, base=None):
    img = base.copy() if base else Image.new('RGBA', (W, H), (0, 0, 0, 0))
    px = img.load()
    for (x, y), c in cv.items():
        px[x, y] = PAL[c] + (255,)
    return img




# ----------------------------------------------------------------------------- supplied frames
# If art/tux-frames/ holds frames (345×80, transparent background), the foreground is built
# from them as-is. (Any #FF00FF pixels are still keyed out, for older opaque frames.)
FRAMES_DIR = ROOT / 'art/tux-frames'
MAGENTA = (255, 0, 255)
# Idle pacing at 12 fps: hold the still frame ~2.6 s, one blink (10-12), then back to the still (38 ticks).
IDLE_SEQUENCE = [1] * 23 + list(range(2, 17))   # long opening hold, then the 15-frame blink (atlas.json: 1880 ms, then ~85 ms each)
FPS = 12
HEAD_SUPPLIED = {'x': 286, 'hatTop': 9}


def supplied_frame(name):
    img = Image.open(FRAMES_DIR / f'{name}.png').convert('RGBA')
    assert img.size == (W, H), f'{name}.png must be {W}×{H}, got {img.size}'
    px = img.load()
    for y in range(H):
        for x in range(W):
            if px[x, y][:3] == MAGENTA:
                px[x, y] = (0, 0, 0, 0)
    return img


def supplied_path(path):
    img = Image.open(path).convert('RGBA')
    assert img.size == (W, H), f'{path.name} must be {W}×{H}, got {img.size}'
    return img


def image_sheet(images):
    out = Image.new('RGBA', (W * len(images), H), (0, 0, 0, 0))
    for i, img in enumerate(images):
        out.paste(img, (i * W, 0))
    return out


def main():
    out = ROOT / 'public/scene'
    out.mkdir(parents=True, exist_ok=True)
    times = ('night', 'dawn', 'day', 'dusk')
    for old in out.glob('bg-*.png'):
        old.unlink(missing_ok=True)
    tile_frames = {t: [to_tile_image(tile(t, f)) for f in range(TILE_FRAMES)] for t in times}
    sky_frames = {t: [to_image(sky(t, f)) for f in range(SKY_FRAMES)] for t in times}
    tiles = {t: frames[0] for t, frames in tile_frames.items()}
    skies = {t: frames[0] for t, frames in sky_frames.items()}
    front_img = to_image(front())
    for t in times:
        vsheet(tile_frames[t]).save(out / f'tile-{t}.png', optimize=True)
        vsheet(sky_frames[t]).save(out / f'sky-{t}.png', optimize=True)
        vsheet([to_image(glint_layer(t, f)) for f in range(SKY_FRAMES)]).save(out / f'glint-{t}.png', optimize=True)
    to_tile_image(clouds()).save(out / 'clouds.png', optimize=True)
    to_tile_image(clouds_far()).save(out / 'clouds-far.png', optimize=True)
    vsheet([to_image(meteor(f)) for f in range(METEOR_FRAMES)]).save(out / 'meteor.png', optimize=True)
    front_img.save(out / 'front.png', optimize=True)
    supplied = (FRAMES_DIR / 'idle-01.png').exists()
    if supplied:
        cache = {}
        get = lambda name: cache.setdefault(name, supplied_frame(name))
        idle_imgs = [get(f'idle-{i:02d}') for i in IDLE_SEQUENCE]
        head = HEAD_SUPPLIED
    else:
        idle = idle_frames()
        idle_imgs = [to_image(cv) for cv in idle]
        head = HEAD
    image_sheet(idle_imgs).save(out / 'fg-idle.png', optimize=True)
    for old in out.glob('catch-*.png'):
        old.unlink()
    for old in (out / 'fg-catch.png', out / 'fg-miss.png'):
        old.unlink(missing_ok=True)

    data = {
        'width': W, 'height': H, 'scale': 2, 'tileWidth': TILE_W,
        'tile': {'frames': TILE_FRAMES, 'fps': 4},
        'sky': {'frames': SKY_FRAMES, 'fps': 4},
        'meteor': {'frames': METEOR_FRAMES},
        'idle': {'frames': len(idle_imgs), 'fps': FPS},
        'head': {'x': head['x'], 'hatTop': head['hatTop']},
    }
    (ROOT / 'src/data/scene.json').write_text(json.dumps(data, indent=2) + '\n')

    # A still (night, first frame) at 2× for the social preview cards.
    still = compose(W, skies['night'], tiles['night'], front_img, idle_imgs[0])
    still.resize((W * 2, H * 2), Image.NEAREST).save(ROOT / 'src/assets/scene-still.png', optimize=True)
    print(json.dumps(data))

    if '--preview' in sys.argv:
        pdir = Path(sys.argv[sys.argv.index('--preview') + 1])
        pdir.mkdir(parents=True, exist_ok=True)
        cloud_img = to_tile_image(clouds_far())
        cloud_img.alpha_composite(to_tile_image(clouds()))
        for t in times:
            frames = []
            for k in range(24):
                sky_f = sky_frames[t][k % SKY_FRAMES].copy()
                if t == 'night' and 10 <= k < 10 + METEOR_FRAMES - 1:
                    sky_f.alpha_composite(to_image(meteor(k - 9)))
                if t == 'day':
                    shifted = Image.new('RGBA', (W, H), (0, 0, 0, 0))
                    for x in range(-TILE_W, W, TILE_W):
                        shifted.alpha_composite(cloud_img, (x + k, 0)) if x + k >= 0 else shifted.alpha_composite(cloud_img.crop((-(x + k), 0, TILE_W, H)), (0, 0))
                    sky_f.alpha_composite(shifted)
                img = compose(720, sky_f, tile_frames[t][k % TILE_FRAMES], front_img, idle_imgs[k % len(idle_imgs)], to_image(glint_layer(t, k % SKY_FRAMES)))
                frames.append(img.convert('RGB').resize((720 * 2, H * 2), Image.NEAREST))
            frames[0].save(pdir / f'{t}.gif', save_all=True, append_images=frames[1:], duration=250, loop=0)
            frames[0].save(pdir / f'{t}.png')


if __name__ == '__main__':
    main()
