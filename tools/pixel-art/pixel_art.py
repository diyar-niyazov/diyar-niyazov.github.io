#!/usr/bin/env python3
"""pixel_art.py: convert raster images into clean, grid-aligned pixel art.

Every step is a deterministic mathematical operation. Nothing here knows about any
particular character or shape, and nothing is drawn by hand.

Pipeline (per image):
  1. load            RGBA; fully transparent source pixels count as background
  2. grid            detect the source's pixel pitch + phase (or take --grid / --grid-offset)
  3. sample          one logical pixel per grid cell, by palette-index majority vote
                     over the cell's central window (this is the grid correction)
  4. quantize        nearest palette color by perceptual distance (CIEDE2000 by default)
  5. cleanup         optional, each OFF by default: --remove-isolated, --denoise,
                     --open, --close, --min-component
  6. place           position the result on the logical canvas (--align, --offset, --trim)
  7. temporal        optional, for animations: revert tiny frame-to-frame flicker
  8. export          native PNG, N× nearest-neighbor PNG, optional transparent PNGs
  9. preview         optional contact sheet, before/after comparisons, animated GIFs
 10. validate        optional, automated checks; exits 1 if any check fails

Example:
  python pixel_art.py --input art/frames/ --output art/processed/ \\
      --width 345 --height 80 --scale 4 --palette kitty --key-color "#FF00FF" \\
      --remove-background --denoise --validate --preview

Exit codes: 0 success, 1 validation failed, 2 usage or input error.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import deque
from dataclasses import dataclass, field, asdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

__version__ = '1.0.0'

# --------------------------------------------------------------------------- palettes

PALETTES = {
    # The "kitty" palette, with the chroma key last.
    'kitty': ['#131318', '#46464F', '#8E8C98', '#C7C5D0', '#E4E1E9', '#BFC2FF', '#E8B9D5', '#FFD8ED', '#FF00FF'],
}
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff'}


class PixelArtError(Exception):
    """A user-facing error (bad input, bad option). Reported without a traceback."""


def parse_hex(color: str) -> tuple[int, int, int]:
    s = color.strip().lstrip('#')
    if len(s) == 3:
        s = ''.join(ch * 2 for ch in s)
    if not re.fullmatch(r'[0-9a-fA-F]{6}', s):
        raise PixelArtError(f'not a hex color: {color!r} (expected e.g. #FF00FF)')
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def to_hex(rgb) -> str:
    return '#{:02X}{:02X}{:02X}'.format(*[int(v) for v in rgb[:3]])


def load_palette(spec: str, key: tuple[int, int, int] | None) -> np.ndarray:
    """A named palette, a comma-separated hex list, or a file (hex per line, or a GIMP .gpl)."""
    if spec in PALETTES:
        colors = [parse_hex(c) for c in PALETTES[spec]]
    elif Path(spec).is_file():
        colors = []
        for line in Path(spec).read_text().splitlines():
            line = line.strip()
            if not line or line.startswith(('#', ';', '//')) and not re.fullmatch(r'#[0-9a-fA-F]{3,6}', line):
                continue
            if line.startswith(('GIMP', 'Name:', 'Columns:')):
                continue
            gpl = re.match(r'^(\d+)\s+(\d+)\s+(\d+)', line)
            colors.append(tuple(int(v) for v in gpl.groups()) if gpl else parse_hex(line.split()[0]))
    else:
        colors = [parse_hex(c) for c in spec.split(',') if c.strip()]
    if not colors:
        raise PixelArtError(f'palette {spec!r} has no colors')
    if key is not None and key not in colors:
        colors.append(key)
    unique = list(dict.fromkeys(colors))
    if len(unique) != len(colors):
        raise PixelArtError('palette contains duplicate colors')
    return np.array(unique, dtype=np.uint8)


# --------------------------------------------------------------------------- color science

def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (uint8 or float 0..255, shape (..., 3)) to CIE L*a*b* (D65)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    d = 6 / 29
    f = np.where(xyz > d ** 3, np.cbrt(xyz), xyz / (3 * d * d) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def ciede2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """CIEDE2000 color difference, broadcasting over leading dimensions."""
    L1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cbar = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cbar ** 7 / (Cbar ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp = L2 - L1
    dCp = C2p - C1p
    dh = h2p - h1p
    dh = np.where(C1p * C2p == 0, 0, np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh)))
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh) / 2)
    Lbp = (L1 + L2) / 2
    Cbp = (C1p + C2p) / 2
    hsum = h1p + h2p
    hbp = np.where(C1p * C2p == 0, hsum,
                   np.where(np.abs(h1p - h2p) <= 180, hsum / 2, np.where(hsum < 360, (hsum + 360) / 2, (hsum - 360) / 2)))
    T = (1 - 0.17 * np.cos(np.radians(hbp - 30)) + 0.24 * np.cos(np.radians(2 * hbp))
         + 0.32 * np.cos(np.radians(3 * hbp + 6)) - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    dtheta = 30 * np.exp(-(((hbp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25.0 ** 7))
    Sl = 1 + 0.015 * (Lbp - 50) ** 2 / np.sqrt(20 + (Lbp - 50) ** 2)
    Sc = 1 + 0.045 * Cbp
    Sh = 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dtheta)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


def nearest_palette_index(rgb: np.ndarray, palette: np.ndarray, metric: str = 'ciede2000') -> np.ndarray:
    """Index of the nearest palette color for every pixel of rgb (..., 3). Ties go to the lower index."""
    flat = rgb.reshape(-1, 3)
    uniq, inverse = np.unique(flat, axis=0, return_inverse=True)   # only score each distinct color once
    if metric == 'rgb':
        d = np.sum((uniq[:, None, :].astype(np.float64) - palette[None, :, :].astype(np.float64)) ** 2, axis=-1)
    else:
        lu, lp = srgb_to_lab(uniq)[:, None, :], srgb_to_lab(palette)[None, :, :]
        d = ciede2000(lu, lp) if metric == 'ciede2000' else np.sum((lu - lp) ** 2, axis=-1)
    return np.argmin(d, axis=1)[inverse.reshape(-1)].reshape(rgb.shape[:-1])


# --------------------------------------------------------------------------- grid detection

@dataclass
class AxisGrid:
    pitch: float       # source pixels per logical pixel
    offset: float      # position of a cell boundary, in source pixels (0 <= offset < pitch)
    confidence: float  # 0..1
    method: str


def edge_profile(rgb: np.ndarray, axis: int) -> np.ndarray:
    """Edge strength at each boundary position along an axis (index x = boundary before pixel x)."""
    lab = srgb_to_lab(rgb)
    diff = np.abs(np.diff(lab, axis=axis)).sum(axis=-1)
    prof = diff.sum(axis=1 - axis)
    return np.concatenate([[0.0], prof])


def detect_axis(profile: np.ndarray, min_pitch: float = 2.0, max_pitch: float | None = None,
                step: float = 0.005, harmonic_ratio: float = 0.85) -> AxisGrid:
    """Find the comb period of the edge profile with a discrete Fourier scan.

    For a true pitch p, edges sit at offset + k·p, so the normalized Fourier magnitude at
    frequency 1/p is high. p/2, p/3 score just as high (the comb also lines up there), while
    2p scores low, so the largest strong peak is the pitch.
    """
    n = len(profile)
    total = profile.sum()
    if total <= 0:
        raise PixelArtError('image has no edges; cannot detect a pixel grid (use --grid N)')
    max_pitch = max_pitch or max(min_pitch + 1, n / 4)
    pitches = np.arange(min_pitch, max_pitch + step / 2, step)
    x = np.arange(n, dtype=np.float64)
    scores = np.empty(len(pitches))
    phases = np.empty(len(pitches))
    for start in range(0, len(pitches), 512):                       # chunked to bound memory
        p = pitches[start:start + 512, None]
        z = (profile[None, :] * np.exp(-2j * np.pi * x[None, :] / p)).sum(axis=1)
        scores[start:start + 512] = np.abs(z) / total
        phases[start:start + 512] = np.angle(z)
    peaks = [i for i in range(len(scores))
             if (i == 0 or scores[i] >= scores[i - 1]) and (i == len(scores) - 1 or scores[i] >= scores[i + 1])]
    best = scores.max()
    strong = [i for i in peaks if scores[i] >= harmonic_ratio * best]
    i = max(strong, key=lambda k: pitches[k])
    p = float(pitches[i])
    offset = float((-phases[i] / (2 * np.pi) * p) % p)
    return AxisGrid(pitch=round(p, 4), offset=round(offset, 4), confidence=round(float(scores[i]), 4), method='fourier')


def detect_grid(rgba: np.ndarray, canvas: tuple[int, int] | None) -> tuple[AxisGrid, AxisGrid]:
    """Grid for (x, y). An exact integer multiple of the canvas size wins outright."""
    h, w = rgba.shape[:2]
    if canvas:
        cw, ch = canvas
        if w % cw == 0 and h % ch == 0 and w // cw == h // ch and w // cw >= 1:
            k = float(w // cw)
            return AxisGrid(k, 0.0, 1.0, 'size-ratio'), AxisGrid(k, 0.0, 1.0, 'size-ratio')
    rgb = rgba[..., :3]
    gx = detect_axis(edge_profile(rgb, axis=1))
    gy = detect_axis(edge_profile(rgb, axis=0))
    return gx, gy


# --------------------------------------------------------------------------- sampling

def cell_windows(length: int, g: AxisGrid, fraction: float) -> list[tuple[int, int]]:
    """[start, end) source ranges of the central `fraction` of each grid cell along one axis."""
    p, o = g.pitch, g.offset
    j0 = math.floor((0 - o) / p - 0.5) + 1
    out = []
    j = j0
    while True:
        centre = o + (j + 0.5) * p
        if centre >= length:
            break
        if centre >= 0:
            half = max(0.5, fraction * p / 2)
            a = max(0, int(math.floor(centre - half + 0.5)))
            b = min(length, max(a + 1, int(math.floor(centre + half + 0.5))))
            out.append((a, b))
        j += 1
    return out


def sample_grid(index: np.ndarray, gx: AxisGrid, gy: AxisGrid, fraction: float, n_colors: int) -> np.ndarray:
    """One palette index per cell: the most common index in the cell's central window (ties: lower index)."""
    xs = cell_windows(index.shape[1], gx, fraction)
    ys = cell_windows(index.shape[0], gy, fraction)
    out = np.empty((len(ys), len(xs)), dtype=np.int64)
    for r, (y0, y1) in enumerate(ys):
        band = index[y0:y1]
        for c, (x0, x1) in enumerate(xs):
            out[r, c] = np.bincount(band[:, x0:x1].ravel(), minlength=n_colors).argmax()
    return out


# --------------------------------------------------------------------------- cleanup (all optional)

NEIGHBORS_8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
NEIGHBORS_4 = [(-1, 0), (0, -1), (0, 1), (1, 0)]


def shifted(a: np.ndarray, dy: int, dx: int, fill: int) -> np.ndarray:
    """a shifted so out[y, x] = a[y+dy, x+dx], padding with `fill`."""
    h, w = a.shape
    out = np.full_like(a, fill)
    ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
    xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
    out[yd, xd] = a[ys, xs]
    return out


def neighbor_majority(idx: np.ndarray, n_colors: int, include_self: bool, bg: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Per pixel: most common color among its 3×3 neighborhood and that color's count.
    With bg set, background never wins (used when filling holes). Ties go to the lower index."""
    stack = [shifted(idx, dy, dx, -1) for dy, dx in NEIGHBORS_8]
    if include_self:
        stack.append(idx)
    stack = np.stack(stack)
    counts = np.stack([(stack == k).sum(axis=0) for k in range(n_colors)])
    if bg is not None:
        counts[bg] = -1
    return counts.argmax(axis=0), counts.max(axis=0)


def remove_isolated(idx: np.ndarray, bg: int, n_colors: int, connectivity: int = 8) -> np.ndarray:
    """A non-background pixel with no same-colored neighbor takes its neighbors' majority color."""
    nbrs = NEIGHBORS_8 if connectivity == 8 else NEIGHBORS_4
    same = np.zeros(idx.shape, dtype=bool)
    for dy, dx in nbrs:
        same |= shifted(idx, dy, dx, -1) == idx
    isolated = (idx != bg) & ~same
    if not isolated.any():
        return idx
    majority, _ = neighbor_majority(idx, n_colors, include_self=False)
    out = idx.copy()
    out[isolated] = majority[isolated]
    return out


def mode_filter(idx: np.ndarray, n_colors: int, threshold: int, iterations: int) -> np.ndarray:
    """3×3 majority filter: a pixel takes a color held by ≥ threshold of the 9 cells (itself included)."""
    out = idx
    for _ in range(iterations):
        majority, count = neighbor_majority(out, n_colors, include_self=True)
        change = (count >= threshold) & (majority != out)
        if not change.any():
            break
        out = np.where(change, majority, out)
    return out


def _structuring(shape: str):
    return NEIGHBORS_8 if shape == 'square' else NEIGHBORS_4


def erode(mask: np.ndarray, shape: str) -> np.ndarray:
    out = mask.copy()
    for dy, dx in _structuring(shape):
        out &= shifted(mask.astype(np.int8), dy, dx, 0).astype(bool)
    return out


def dilate(mask: np.ndarray, shape: str) -> np.ndarray:
    out = mask.copy()
    for dy, dx in _structuring(shape):
        out |= shifted(mask.astype(np.int8), dy, dx, 0).astype(bool)
    return out


def morph_open(idx: np.ndarray, bg: int, shape: str, n: int) -> np.ndarray:
    """Opening of the foreground mask; removed pixels become background."""
    mask = idx != bg
    opened = mask
    for _ in range(n):
        opened = erode(opened, shape)
    for _ in range(n):
        opened = dilate(opened, shape)
    out = idx.copy()
    out[mask & ~opened] = bg
    return out


def morph_close(idx: np.ndarray, bg: int, shape: str, n: int, n_colors: int) -> np.ndarray:
    """Closing of the foreground mask; filled pixels take the most common foreground neighbor color."""
    out = idx.copy()
    mask = out != bg
    closed = mask
    for _ in range(n):
        closed = dilate(closed, shape)
    for _ in range(n):
        closed = erode(closed, shape)
    new = closed & ~mask
    for _ in range(max(1, 2 * n)):              # fill inward until every new pixel has a color
        if not new.any():
            break
        majority, count = neighbor_majority(out, n_colors, include_self=False, bg=bg)
        ready = new & (count > 0)
        out[ready] = majority[ready]
        new &= ~ready
    return out


def label_components(mask: np.ndarray, connectivity: int = 8) -> tuple[np.ndarray, list[int]]:
    """Connected components of a boolean mask. Returns (labels, sizes); label 0 = not in mask."""
    labels = np.zeros(mask.shape, dtype=np.int64)
    sizes = [0]
    nbrs = NEIGHBORS_8 if connectivity == 8 else NEIGHBORS_4
    h, w = mask.shape
    for y, x in zip(*np.nonzero(mask)):
        if labels[y, x]:
            continue
        lab = len(sizes)
        labels[y, x] = lab
        size, queue = 0, deque([(y, x)])
        while queue:
            cy, cx = queue.popleft()
            size += 1
            for dy, dx in nbrs:
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not labels[ny, nx]:
                    labels[ny, nx] = lab
                    queue.append((ny, nx))
        sizes.append(size)
    return labels, sizes


def remove_small_components(idx: np.ndarray, bg: int, min_size: int, connectivity: int = 8) -> np.ndarray:
    labels, sizes = label_components(idx != bg, connectivity)
    small = np.array([s < min_size for s in sizes])
    small[0] = False
    out = idx.copy()
    out[small[labels]] = bg
    return out


# --------------------------------------------------------------------------- placement

def place_on_canvas(idx: np.ndarray, bg: int, canvas: tuple[int, int], align: tuple[str, str],
                    offset: tuple[int, int], trim: bool, overflow: str) -> np.ndarray:
    cw, ch = canvas
    if trim:
        ys, xs = np.nonzero(idx != bg)
        if len(ys):
            idx = idx[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = idx.shape
    if (w > cw or h > ch) and overflow == 'error':
        raise PixelArtError(f'image is {w}×{h} logical pixels after sampling but the canvas is {cw}×{ch}; '
                            f'use --overflow crop, a larger canvas, or a different --grid')
    ax, ay = align
    x = {'left': 0, 'center': (cw - w) // 2, 'right': cw - w}[ax] + offset[0]
    y = {'top': 0, 'middle': (ch - h) // 2, 'bottom': ch - h}[ay] + offset[1]
    out = np.full((ch, cw), bg, dtype=idx.dtype)
    sx0, sy0 = max(0, -x), max(0, -y)
    dx0, dy0 = max(0, x), max(0, y)
    wc, hc = min(w - sx0, cw - dx0), min(h - sy0, ch - dy0)
    if wc > 0 and hc > 0:
        out[dy0:dy0 + hc, dx0:dx0 + wc] = idx[sy0:sy0 + hc, sx0:sx0 + wc]
    return out


# --------------------------------------------------------------------------- temporal consistency

def temporal_consistency(frames: list[np.ndarray], min_region: int, reference: int | None = None,
                         connectivity: int = 8) -> tuple[list[np.ndarray], list[int]]:
    """Revert small frame-vs-reference differences (flicker) and keep larger ones (movement).

    The reference is the per-pixel mode across all frames (ties: lower index), or one frame.
    For each frame, pixels that differ from the reference are grouped into connected regions;
    regions smaller than `min_region` pixels are reverted. Returns (frames, reverted counts).
    """
    if not frames:
        return frames, []
    stack = np.stack(frames)
    if reference is None:
        n_colors = int(stack.max()) + 1
        counts = np.stack([(stack == k).sum(axis=0) for k in range(n_colors)])
        ref = counts.argmax(axis=0)
    else:
        ref = stack[reference]
    out, reverted = [], []
    for f in frames:
        diff = f != ref
        labels, sizes = label_components(diff, connectivity)
        small = np.array([s < min_region for s in sizes])
        small[0] = False
        mask = small[labels]
        g = f.copy()
        g[mask] = ref[mask]
        out.append(g)
        reverted.append(int(mask.sum()))
    return out, reverted


# --------------------------------------------------------------------------- export, previews, validation

def index_to_rgb(idx: np.ndarray, palette: np.ndarray) -> np.ndarray:
    return palette[idx]


def upscale(arr: np.ndarray, k: int) -> np.ndarray:
    return np.repeat(np.repeat(arr, k, axis=0), k, axis=1)


def to_transparent(idx: np.ndarray, palette: np.ndarray, bg: int) -> np.ndarray:
    rgb = palette[idx]
    alpha = np.where(idx == bg, 0, 255).astype(np.uint8)
    rgb = np.where((idx == bg)[..., None], 0, rgb).astype(np.uint8)
    return np.dstack([rgb, alpha])


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]


def sequence_name(stem: str) -> str:
    """'idle-01' -> 'idle'; frames whose names differ only by a trailing number form one animation."""
    base = re.sub(r'[\s._-]*\d+$', '', stem)
    return base or 'frames'


def font():
    try:
        return ImageFont.load_default(size=12)
    except TypeError:          # older Pillow
        return ImageFont.load_default()


def contact_sheet(images: list[tuple[str, Image.Image]], columns: int, bg: tuple[int, int, int], scale: int) -> Image.Image:
    if not images:
        raise PixelArtError('no images for the contact sheet')
    w, h = images[0][1].size
    w, h = w * scale, h * scale
    label_h = 18
    rows = math.ceil(len(images) / columns)
    sheet = Image.new('RGB', (columns * (w + 8) + 8, rows * (h + label_h + 8) + 8), (40, 40, 48))
    draw = ImageDraw.Draw(sheet)
    for i, (name, img) in enumerate(images):
        x = 8 + (i % columns) * (w + 8)
        y = 8 + (i // columns) * (h + label_h + 8)
        tile = Image.new('RGBA', (w, h), bg + (255,))
        tile.alpha_composite(img.convert('RGBA').resize((w, h), Image.NEAREST))
        sheet.paste(tile.convert('RGB'), (x, y + label_h))
        draw.text((x, y + 2), name, fill=(220, 220, 230), font=font())
    return sheet


def comparison(before: Image.Image, after: Image.Image, bg: tuple[int, int, int], height: int) -> Image.Image:
    def fit(img, smooth):
        scale = height / img.height
        return img.convert('RGBA').resize((max(1, round(img.width * scale)), height),
                                          Image.LANCZOS if smooth else Image.NEAREST)
    a, b = fit(before, True), fit(after, False)
    out = Image.new('RGBA', (a.width + b.width + 24, height + 26), (40, 40, 48, 255))
    for x, img, label in ((8, a, 'before'), (a.width + 16, b, 'after')):
        tile = Image.new('RGBA', img.size, bg + (255,))
        tile.alpha_composite(img)
        out.paste(tile, (x, 22))
        ImageDraw.Draw(out).text((x, 4), label, fill=(220, 220, 230), font=font())
    return out.convert('RGB')


def save_gif(frames: list[Image.Image], path: Path, fps: float, bg: tuple[int, int, int], scale: int):
    rgb = []
    for f in frames:
        tile = Image.new('RGBA', f.size, bg + (255,))
        tile.alpha_composite(f.convert('RGBA'))
        rgb.append(tile.convert('RGB').resize((f.width * scale, f.height * scale), Image.NEAREST))
    rgb[0].save(path, save_all=True, append_images=rgb[1:], duration=round(1000 / fps), loop=0, optimize=False)


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ''


def validate_outputs(native_dir: Path, scaled_dir: Path, transparent_dir: Path | None, names: list[str],
                     palette: np.ndarray, canvas: tuple[int, int], scale: int, key: tuple[int, int, int] | None,
                     reserve: list[tuple[int, int, int, int]], identical: list[tuple[str, str]]) -> list[Check]:
    checks: list[Check] = []
    pal = {tuple(int(v) for v in c) for c in palette}
    cw, ch = canvas
    natives = {}
    for name in names:
        n = np.asarray(Image.open(native_dir / f'{name}.png').convert('RGB'))
        s = np.asarray(Image.open(scaled_dir / f'{name}.png').convert('RGB'))
        natives[name] = n
        checks.append(Check(f'{name}: native size', n.shape[:2] == (ch, cw), f'{n.shape[1]}×{n.shape[0]}'))
        checks.append(Check(f'{name}: scaled size', s.shape[:2] == (ch * scale, cw * scale), f'{s.shape[1]}×{s.shape[0]}'))
        if s.shape[:2] == (ch * scale, cw * scale) and n.shape[:2] == (ch, cw):
            blocks = s.reshape(ch, scale, cw, scale, 3)
            uniform = (blocks == blocks[:, :1, :, :1, :]).all()
            checks.append(Check(f'{name}: every {scale}×{scale} block uniform', bool(uniform)))
            checks.append(Check(f'{name}: scaled matches native', bool((blocks[:, 0, :, 0, :] == n).all())))
        colors = {tuple(int(v) for v in c) for c in np.unique(n.reshape(-1, 3), axis=0)}
        off = colors - pal
        checks.append(Check(f'{name}: palette only', not off, ', '.join(to_hex(c) for c in sorted(off))))
        for (x0, y0, x1, y1) in reserve:
            region = n[y0:y1 + 1, x0:x1 + 1]
            fg = 0 if key is None else int((region != np.array(key)).any(axis=-1).sum())
            checks.append(Check(f'{name}: reserved area {x0},{y0}-{x1},{y1} empty', fg == 0, f'{fg} foreground px'))
        if transparent_dir is not None:
            t = np.asarray(Image.open(transparent_dir / f'{name}.png').convert('RGBA'))
            alphas = set(np.unique(t[..., 3]).tolist())
            checks.append(Check(f'{name}: binary alpha', alphas <= {0, 255}, f'alpha values {sorted(alphas)}'))
            if key is not None:
                leftover = int(((t[..., :3] == np.array(key)).all(axis=-1) & (t[..., 3] == 255)).sum())
                checks.append(Check(f'{name}: no opaque key color left', leftover == 0, f'{leftover} px'))
    for a, b in identical:
        if a in natives and b in natives:
            same = natives[a].shape == natives[b].shape and bool((natives[a] == natives[b]).all())
            checks.append(Check(f'{a} identical to {b}', same))
        else:
            checks.append(Check(f'{a} identical to {b}', False, 'frame not found'))
    return checks


# --------------------------------------------------------------------------- driver

@dataclass
class Options:
    width: int = 345
    height: int = 80
    scale: int = 4
    palette: str = 'kitty'
    key_color: str | None = '#FF00FF'
    metric: str = 'ciede2000'
    grid: str = 'auto'
    grid_offset: tuple[float, float] | None = None
    sample_fraction: float = 0.5
    min_confidence: float = 0.35
    remove_background: bool = False
    alpha_threshold: int = 128
    remove_isolated: bool = False
    isolated_connectivity: int = 8
    denoise: bool = False
    denoise_threshold: int = 6
    denoise_iterations: int = 1
    open: int = 0
    close: int = 0
    morph_shape: str = 'cross'
    min_component: int = 0
    align: tuple[str, str] = ('left', 'top')
    offset: tuple[int, int] = (0, 0)
    trim: bool = False
    overflow: str = 'error'
    temporal: bool = False
    temporal_min_region: int = 2
    temporal_reference: str | None = None
    preview: bool = False
    preview_bg: str = '#131318'
    preview_scale: int = 2
    gif_fps: float = 8.0
    sheet_columns: int = 4
    validate: bool = False
    reserve: list[tuple[int, int, int, int]] = field(default_factory=list)
    identical: list[tuple[str, str]] = field(default_factory=list)
    overwrite: bool = False
    quiet: bool = False


def gather_inputs(path: Path) -> list[Path]:
    if not path.exists():
        raise PixelArtError(f'input not found: {path}')
    if path.is_file():
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            raise PixelArtError(f'not a supported image: {path}')
        return [path]
    files = sorted((p for p in path.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES),
                   key=lambda p: natural_key(p.name))
    if not files:
        raise PixelArtError(f'no images found in {path}')
    return files


def load_rgba(path: Path) -> np.ndarray:
    try:
        with Image.open(path) as im:
            im.seek(0)
            return np.asarray(im.convert('RGBA'))
    except (OSError, ValueError) as e:
        raise PixelArtError(f'cannot read image {path}: {e}') from e


def process_image(rgba: np.ndarray, palette: np.ndarray, bg: int | None, opts: Options) -> tuple[np.ndarray, dict]:
    """One image to a canvas-sized array of palette indices. Returns (indices, info)."""
    canvas = (opts.width, opts.height)
    rgb = rgba[..., :3]
    index = nearest_palette_index(rgb, palette, opts.metric)
    if bg is not None:
        index = np.where(rgba[..., 3] < opts.alpha_threshold, bg, index)

    info: dict = {}
    if opts.grid == 'none':
        logical = index
        info['grid'] = 'none'
    else:
        if opts.grid == 'auto':
            gx, gy = detect_grid(rgba, canvas)
        else:
            try:
                p = float(opts.grid)
            except ValueError as e:
                raise PixelArtError(f'--grid must be auto, none or a number, not {opts.grid!r}') from e
            if p < 1:
                raise PixelArtError('--grid must be at least 1')
            gx, gy = AxisGrid(p, 0.0, 1.0, 'given'), AxisGrid(p, 0.0, 1.0, 'given')
        if opts.grid_offset is not None:
            gx = AxisGrid(gx.pitch, opts.grid_offset[0] % gx.pitch, gx.confidence, gx.method)
            gy = AxisGrid(gy.pitch, opts.grid_offset[1] % gy.pitch, gy.confidence, gy.method)
        for name, g in (('x', gx), ('y', gy)):
            if g.confidence < opts.min_confidence:
                raise PixelArtError(f'grid detection along {name} is unreliable (confidence {g.confidence:.2f}); '
                                    f'pass --grid N (and --grid-offset X,Y) explicitly')
        info['grid'] = {'x': asdict(gx), 'y': asdict(gy)}
        logical = sample_grid(index, gx, gy, opts.sample_fraction, len(palette))
    info['logical_size'] = [int(logical.shape[1]), int(logical.shape[0])]

    n = len(palette)
    bgi = bg if bg is not None else -1
    if opts.remove_isolated:
        logical = remove_isolated(logical, bgi, n, opts.isolated_connectivity)
    if opts.denoise:
        logical = mode_filter(logical, n, opts.denoise_threshold, opts.denoise_iterations)
    if opts.open:
        if bg is None:
            raise PixelArtError('--open needs a background color (--key-color)')
        logical = morph_open(logical, bg, opts.morph_shape, opts.open)
    if opts.close:
        if bg is None:
            raise PixelArtError('--close needs a background color (--key-color)')
        logical = morph_close(logical, bg, opts.morph_shape, opts.close, n)
    if opts.min_component:
        if bg is None:
            raise PixelArtError('--min-component needs a background color (--key-color)')
        logical = remove_small_components(logical, bg, opts.min_component)

    if bg is None and (logical.shape[1], logical.shape[0]) != canvas:
        raise PixelArtError('placing an image on a larger/smaller canvas needs a background (--key-color)')
    placed = place_on_canvas(logical, bg if bg is not None else 0, canvas, opts.align, opts.offset, opts.trim, opts.overflow)
    return placed, info


def run(input_path: Path, output_dir: Path, opts: Options) -> int:
    log = (lambda *a: None) if opts.quiet else (lambda *a: print(*a, file=sys.stderr))
    if opts.width < 1 or opts.height < 1:
        raise PixelArtError('--width and --height must be positive')
    if opts.scale < 1:
        raise PixelArtError('--scale must be a positive integer')
    if not 0 < opts.sample_fraction <= 1:
        raise PixelArtError('--sample-fraction must be in (0, 1]')
    if opts.remove_background and opts.key_color is None:
        raise PixelArtError('--remove-background needs --key-color')

    files = gather_inputs(input_path)
    input_root = input_path if input_path.is_dir() else input_path.parent
    out_res, in_res = output_dir.resolve(), input_root.resolve()
    if out_res == in_res:
        raise PixelArtError('output directory must differ from the input directory (inputs are never modified)')
    if input_path.is_dir() and in_res in out_res.parents:
        pass  # a subfolder of the input is fine: only top-level files are read as inputs
    if output_dir.exists() and any(output_dir.iterdir()) and not opts.overwrite:
        raise PixelArtError(f'output directory {output_dir} is not empty; pass --overwrite to replace its contents')

    key = parse_hex(opts.key_color) if opts.key_color else None
    palette = load_palette(opts.palette, key)
    bg = None if key is None else int(np.nonzero((palette == np.array(key)).all(axis=1))[0][0])

    names, frames, infos, sources = [], [], {}, {}
    seen = set()
    for f in files:
        name = f.stem
        if name in seen:
            raise PixelArtError(f'two inputs share the name {name!r} (e.g. {name}.png and {name}.jpg)')
        seen.add(name)
        rgba = load_rgba(f)
        idx, info = process_image(rgba, palette, bg, opts)
        names.append(name)
        frames.append(idx)
        infos[name] = info
        sources[name] = f
        log(f'processed {f.name}: logical {info["logical_size"][0]}×{info["logical_size"][1]}')

    if opts.temporal:
        ref = None
        if opts.temporal_reference:
            if opts.temporal_reference not in names:
                raise PixelArtError(f'--temporal-reference {opts.temporal_reference!r} is not one of the inputs')
            ref = names.index(opts.temporal_reference)
        frames, reverted = temporal_consistency(frames, opts.temporal_min_region, ref)
        for name, r in zip(names, reverted):
            infos[name]['temporal_reverted_px'] = r
        log(f'temporal: reverted {sum(reverted)} flicker pixel(s) across {len(frames)} frames')

    native_dir = output_dir / 'native'
    scaled_dir = output_dir / f'{opts.scale}x'
    trans_dir = output_dir / 'transparent' if opts.remove_background else None
    trans_scaled_dir = output_dir / f'transparent-{opts.scale}x' if opts.remove_background else None
    for d in (native_dir, scaled_dir, trans_dir, trans_scaled_dir):
        if d:
            d.mkdir(parents=True, exist_ok=True)

    finals: dict[str, Image.Image] = {}
    for name, idx in zip(names, frames):
        rgb = index_to_rgb(idx, palette)
        Image.fromarray(rgb, 'RGB').save(native_dir / f'{name}.png')
        Image.fromarray(upscale(rgb, opts.scale), 'RGB').save(scaled_dir / f'{name}.png')
        if opts.remove_background:
            rgba = to_transparent(idx, palette, bg)
            Image.fromarray(rgba, 'RGBA').save(trans_dir / f'{name}.png')
            Image.fromarray(upscale(rgba, opts.scale), 'RGBA').save(trans_scaled_dir / f'{name}.png')
            finals[name] = Image.fromarray(rgba, 'RGBA')
        else:
            finals[name] = Image.fromarray(rgb, 'RGB').convert('RGBA')

    if opts.preview:
        pdir = output_dir / 'previews'
        pdir.mkdir(exist_ok=True)
        pbg = parse_hex(opts.preview_bg)
        contact_sheet([(n, finals[n]) for n in names], opts.sheet_columns, pbg, opts.preview_scale).save(pdir / 'contact-sheet.png')
        for name in names:
            before = Image.open(sources[name]).convert('RGBA')
            comparison(before, finals[name], pbg, opts.height * opts.preview_scale).save(pdir / f'{name}-compare.png')
        groups: dict[str, list[str]] = {}
        for name in names:
            groups.setdefault(sequence_name(name), []).append(name)
        for seq, members in groups.items():
            if len(members) > 1:
                save_gif([finals[m] for m in members], pdir / f'{seq}.gif', opts.gif_fps, pbg, opts.preview_scale)
        log(f'previews written to {pdir}')

    report = {'version': __version__, 'options': {k: v for k, v in asdict(opts).items()},
              'palette': [to_hex(c) for c in palette], 'files': infos}
    status = 0
    if opts.validate:
        checks = validate_outputs(native_dir, scaled_dir, trans_dir, names, palette, (opts.width, opts.height),
                                  opts.scale, key, opts.reserve, opts.identical)
        failed = [c for c in checks if not c.ok]
        report['validation'] = {'passed': len(checks) - len(failed), 'failed': len(failed),
                                'checks': [asdict(c) for c in checks]}
        lines = [f'{"PASS" if c.ok else "FAIL"}  {c.name}' + (f'  ({c.detail})' if c.detail and not c.ok else '') for c in checks]
        (output_dir / 'validation.txt').write_text('\n'.join(lines) + '\n')
        for c in failed:
            log(f'FAIL  {c.name}' + (f'  ({c.detail})' if c.detail else ''))
        log(f'validation: {len(checks) - len(failed)} passed, {len(failed)} failed')
        status = 1 if failed else 0
    (output_dir / 'report.json').write_text(json.dumps(report, indent=2, default=str) + '\n')
    return status


# --------------------------------------------------------------------------- CLI

def _pair(kind):
    def parse(s: str):
        parts = [p.strip() for p in s.split(',')]
        if len(parts) != 2:
            raise argparse.ArgumentTypeError(f'expected two comma-separated values, got {s!r}')
        try:
            return tuple(kind(p) for p in parts)
        except ValueError as e:
            raise argparse.ArgumentTypeError(str(e)) from e
    return parse


def _rect(s: str):
    try:
        x0, y0, x1, y1 = (int(v) for v in s.split(','))
    except ValueError as e:
        raise argparse.ArgumentTypeError(f'expected x0,y0,x1,y1 (inclusive), got {s!r}') from e
    if x1 < x0 or y1 < y0:
        raise argparse.ArgumentTypeError(f'rectangle {s!r} has x1<x0 or y1<y0')
    return x0, y0, x1, y1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog='pixel_art.py',
        description='Convert raster images into clean, grid-aligned pixel art (deterministic; no hand-drawn changes).',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split('Example:')[1] if 'Example:' in __doc__ else None)
    io = p.add_argument_group('input / output')
    io.add_argument('--input', '-i', required=True, type=Path, help='an image file or a directory of images')
    io.add_argument('--output', '-o', required=True, type=Path, help='output directory (never the input directory)')
    io.add_argument('--overwrite', action='store_true', help='allow writing into a non-empty output directory')
    io.add_argument('--quiet', '-q', action='store_true', help='only print errors')

    cv = p.add_argument_group('canvas')
    cv.add_argument('--width', type=int, default=345, help='logical canvas width (default 345)')
    cv.add_argument('--height', type=int, default=80, help='logical canvas height (default 80)')
    cv.add_argument('--scale', type=int, default=4, help='integer export scale, nearest-neighbor (default 4)')

    col = p.add_argument_group('color')
    col.add_argument('--palette', default='kitty',
                     help='"kitty", a comma-separated hex list, or a file (hex per line or GIMP .gpl)')
    col.add_argument('--key-color', default='#FF00FF',
                     help='chroma-key background color (added to the palette if missing); "none" to disable')
    col.add_argument('--metric', choices=['ciede2000', 'lab', 'rgb'], default='ciede2000',
                     help='color distance for quantization (default ciede2000)')
    col.add_argument('--alpha-threshold', type=int, default=128,
                     help='source pixels with alpha below this become background (default 128)')
    col.add_argument('--remove-background', action='store_true',
                     help='also export transparent PNGs (key color -> alpha 0, everything else alpha 255)')

    gr = p.add_argument_group('grid')
    gr.add_argument('--grid', default='auto',
                    help='"auto" (detect), "none" (input already logical), or a pitch in source px, e.g. 4 or 7.6')
    gr.add_argument('--grid-offset', type=_pair(float), metavar='X,Y',
                    help='position of a cell boundary in source px (overrides detection)')
    gr.add_argument('--sample-fraction', type=float, default=0.5,
                    help='central fraction of each cell used for the majority vote (default 0.5)')
    gr.add_argument('--min-confidence', type=float, default=0.35,
                    help='fail if grid detection confidence is below this (default 0.35)')

    cl = p.add_argument_group('cleanup (all off by default; each can remove intentional detail)')
    cl.add_argument('--remove-isolated', action='store_true',
                    help='recolor pixels with no same-colored neighbor to their neighbors\' majority')
    cl.add_argument('--isolated-connectivity', type=int, choices=[4, 8], default=8)
    cl.add_argument('--denoise', action='store_true', help='3×3 majority (mode) filter')
    cl.add_argument('--denoise-threshold', type=int, default=6, help='votes needed out of 9 (default 6)')
    cl.add_argument('--denoise-iterations', type=int, default=1)
    cl.add_argument('--open', type=int, default=0, metavar='N', help='morphological opening of the foreground, N steps')
    cl.add_argument('--close', type=int, default=0, metavar='N', help='morphological closing of the foreground, N steps')
    cl.add_argument('--morph-shape', choices=['cross', 'square'], default='cross')
    cl.add_argument('--min-component', type=int, default=0, metavar='N',
                    help='remove foreground components smaller than N pixels (8-connected)')

    pl = p.add_argument_group('placement')
    pl.add_argument('--align', type=_pair(str), default=('left', 'top'), metavar='H,V',
                    help='horizontal (left|center|right) and vertical (top|middle|bottom) alignment')
    pl.add_argument('--offset', type=_pair(int), default=(0, 0), metavar='DX,DY', help='extra shift in logical px')
    pl.add_argument('--trim', action='store_true', help='crop to the foreground before aligning')
    pl.add_argument('--overflow', choices=['error', 'crop'], default='error',
                    help='what to do if the image is larger than the canvas (default error)')

    tm = p.add_argument_group('animation')
    tm.add_argument('--temporal', action='store_true',
                    help='revert small frame-to-frame differences (flicker); larger changes (movement) are kept')
    tm.add_argument('--temporal-min-region', type=int, default=2,
                    help='differences smaller than this many connected px are treated as flicker (default 2)')
    tm.add_argument('--temporal-reference', metavar='NAME',
                    help='compare against this frame (file stem) instead of the per-pixel mode')

    pv = p.add_argument_group('previews and validation')
    pv.add_argument('--preview', action='store_true', help='write contact sheet, before/after comparisons and GIFs')
    pv.add_argument('--preview-bg', default='#131318', help='background for previews (default #131318)')
    pv.add_argument('--preview-scale', type=int, default=2, help='magnification for previews (default 2)')
    pv.add_argument('--gif-fps', type=float, default=8.0, help='GIF frame rate (default 8)')
    pv.add_argument('--sheet-columns', type=int, default=4)
    pv.add_argument('--validate', action='store_true', help='check every output; exit 1 if anything fails')
    pv.add_argument('--reserve', type=_rect, action='append', default=[], metavar='X0,Y0,X1,Y1',
                    help='a logical area that must stay empty (repeatable)')
    pv.add_argument('--expect-identical', type=_pair(str), action='append', default=[], metavar='A,B',
                    help='two frame names that must be pixel-identical (repeatable)')
    p.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    return p


def options_from_args(a: argparse.Namespace) -> Options:
    h, v = a.align
    if h not in ('left', 'center', 'right') or v not in ('top', 'middle', 'bottom'):
        raise PixelArtError('--align must be H,V with H in left|center|right and V in top|middle|bottom')
    return Options(
        width=a.width, height=a.height, scale=a.scale, palette=a.palette,
        key_color=None if a.key_color.lower() == 'none' else a.key_color, metric=a.metric,
        grid=a.grid, grid_offset=a.grid_offset, sample_fraction=a.sample_fraction, min_confidence=a.min_confidence,
        remove_background=a.remove_background, alpha_threshold=a.alpha_threshold,
        remove_isolated=a.remove_isolated, isolated_connectivity=a.isolated_connectivity,
        denoise=a.denoise, denoise_threshold=a.denoise_threshold, denoise_iterations=a.denoise_iterations,
        open=a.open, close=a.close, morph_shape=a.morph_shape, min_component=a.min_component,
        align=(h, v), offset=a.offset, trim=a.trim, overflow=a.overflow,
        temporal=a.temporal, temporal_min_region=a.temporal_min_region, temporal_reference=a.temporal_reference,
        preview=a.preview, preview_bg=a.preview_bg, preview_scale=a.preview_scale, gif_fps=a.gif_fps,
        sheet_columns=a.sheet_columns, validate=a.validate, reserve=a.reserve, identical=a.expect_identical,
        overwrite=a.overwrite, quiet=a.quiet)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        opts = options_from_args(args)
        return run(args.input, args.output, opts)
    except PixelArtError as e:
        print(f'error: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
