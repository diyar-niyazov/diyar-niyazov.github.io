"""Tests for pixel_art.py, using only synthetic images (seeded random blocks of palette colors)."""

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pixel_art as pa  # noqa: E402

KEY = (255, 0, 255)
PALETTE = pa.load_palette('kitty', KEY)
BG = len(PALETTE) - 1                     # the key color is last in the kitty palette
FG = list(range(BG))                       # foreground indices


# --------------------------------------------------------------------------- synthetic images

def random_logical(w, h, seed=0, bg_fraction=0.4):
    """A random logical image: blocks of foreground colors on key background, deterministic."""
    rng = np.random.default_rng(seed)
    idx = rng.choice(FG, size=(h, w))
    idx[rng.random((h, w)) < bg_fraction] = BG
    return idx


def render(idx, pitch, offset=(0.0, 0.0), size=None):
    """Upscale a logical index image to source pixels with a possibly fractional pitch and phase."""
    h, w = idx.shape
    W = size[0] if size else int(math.ceil(w * pitch + offset[0]))
    H = size[1] if size else int(math.ceil(h * pitch + offset[1]))
    xs = np.clip(np.floor((np.arange(W) + 0.5 - offset[0]) / pitch).astype(int), 0, w - 1)
    ys = np.clip(np.floor((np.arange(H) + 0.5 - offset[1]) / pitch).astype(int), 0, h - 1)
    return PALETTE[idx[np.ix_(ys, xs)]]


def save(arr, path):
    Image.fromarray(arr.astype(np.uint8)).save(path)
    return path


def opts(**kw):
    base = dict(width=40, height=12, scale=4, quiet=True)
    base.update(kw)
    return pa.Options(**base)


# --------------------------------------------------------------------------- palette and color

def test_palette_parsing_variants(tmp_path):
    assert pa.parse_hex('#fff') == (255, 255, 255)
    assert pa.parse_hex('FF00ff') == (255, 0, 255)
    with pytest.raises(pa.PixelArtError):
        pa.parse_hex('#12345')
    listed = pa.load_palette('#000000,#ffffff', KEY)
    assert listed.tolist() == [[0, 0, 0], [255, 255, 255], [255, 0, 255]]
    f = tmp_path / 'p.gpl'
    f.write_text('GIMP Palette\nName: test\n#\n0 0 0 black\n255 255 255 white\n')
    assert pa.load_palette(str(f), None).tolist() == [[0, 0, 0], [255, 255, 255]]
    with pytest.raises(pa.PixelArtError):
        pa.load_palette('#000000,#000000', None)


def test_ciede2000_reference_pairs():
    # Published test data (Sharma, Wu, Dalal 2005).
    pairs = [((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
             ((50.0, 2.5, 0.0), (50.0, 0.0, -2.5), 4.3065),
             ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644)]
    for a, b, expected in pairs:
        d = pa.ciede2000(np.array(a), np.array(b))
        assert abs(float(d) - expected) < 1e-3


def test_quantize_exact_palette_colors_map_to_themselves():
    img = PALETTE[np.arange(len(PALETTE))][None, :, :]
    for metric in ('ciede2000', 'lab', 'rgb'):
        assert pa.nearest_palette_index(img, PALETTE, metric).tolist() == [list(range(len(PALETTE)))]


def test_quantize_near_colors():
    near = (PALETTE.astype(int) + np.array([3, -2, 2])).clip(0, 255)[None, :, :]
    assert pa.nearest_palette_index(near, PALETTE).tolist() == [list(range(len(PALETTE)))]


# --------------------------------------------------------------------------- grid detection and sampling

@pytest.mark.parametrize('pitch,offset', [(4.0, (0.0, 0.0)), (5.0, (2.0, 1.0)), (7.6, (3.1, 2.4)), (3.0, (1.0, 0.0))])
def test_detect_grid_pitch_and_offset(pitch, offset):
    idx = random_logical(60, 30, seed=1)
    rgba = np.dstack([render(idx, pitch, offset), np.full(render(idx, pitch, offset).shape[:2], 255, np.uint8)])
    gx, gy = pa.detect_grid(rgba, canvas=None)
    for g, o in ((gx, offset[0]), (gy, offset[1])):
        assert abs(g.pitch - pitch) < 0.02
        assert min(abs(g.offset - o), pitch - abs(g.offset - o)) < 0.6
        assert g.confidence > 0.5


def test_size_ratio_shortcut():
    idx = random_logical(40, 12, seed=2)
    src = render(idx, 4)
    rgba = np.dstack([src, np.full(src.shape[:2], 255, np.uint8)])
    gx, gy = pa.detect_grid(rgba, canvas=(40, 12))
    assert (gx.pitch, gx.method, gy.pitch) == (4.0, 'size-ratio', 4.0)


@pytest.mark.parametrize('pitch,offset', [(4.0, (0.0, 0.0)), (6.0, (2.0, 3.0)), (7.6, (0.0, 0.0))])
def test_round_trip_reconstruction(pitch, offset):
    idx = random_logical(40, 12, seed=3)
    src = render(idx, pitch, offset)
    rgba = np.dstack([src, np.full(src.shape[:2], 255, np.uint8)])
    out, info = pa.process_image(rgba, PALETTE, BG, opts(overflow='crop'))
    # the first partial cell (if offset > 0) shifts the result; compare the overlapping region
    lw, lh = info['logical_size']
    assert (lw, lh) in {(40, 12), (41, 12), (40, 13), (41, 13)}
    shift_x = 1 if lw == 41 else 0
    shift_y = 1 if lh == 13 else 0
    assert (out[shift_y:shift_y + 12 - shift_y, shift_x:40] == idx[:12 - shift_y, :40 - shift_x]).all() or \
        (out[:12, :40] == idx).all()


def test_reconstruction_survives_noise_and_blur():
    idx = random_logical(40, 12, seed=4, bg_fraction=0.2)
    src = render(idx, 8).astype(np.int16)
    rng = np.random.default_rng(5)
    noisy = np.clip(src + rng.normal(0, 6, src.shape), 0, 255).astype(np.uint8)
    blurred = np.asarray(Image.fromarray(noisy).filter(ImageFilter.GaussianBlur(1.2)))
    rgba = np.dstack([blurred, np.full(blurred.shape[:2], 255, np.uint8)])
    out, _ = pa.process_image(rgba, PALETTE, BG, opts())
    assert (out == idx).mean() > 0.99


def test_transparent_source_pixels_become_background():
    idx = random_logical(40, 12, seed=6, bg_fraction=0.0)
    src = render(idx, 4)
    alpha = np.full(src.shape[:2], 255, np.uint8)
    alpha[:, :16] = 0                                  # left 4 logical columns transparent
    out, _ = pa.process_image(np.dstack([src, alpha]), PALETTE, BG, opts())
    assert (out[:, :4] == BG).all() and (out[:, 4:] == idx[:, 4:]).all()


def test_low_confidence_grid_fails_loudly():
    rng = np.random.default_rng(7)
    noise = rng.integers(0, 256, (90, 130, 3), dtype=np.uint8)
    rgba = np.dstack([noise, np.full(noise.shape[:2], 255, np.uint8)])
    with pytest.raises(pa.PixelArtError, match='unreliable|canvas'):
        pa.process_image(rgba, PALETTE, BG, opts(min_confidence=0.9))


# --------------------------------------------------------------------------- cleanup

def blank(w=12, h=8):
    return np.full((h, w), BG, dtype=np.int64)


def test_isolated_pixel_removal_is_opt_in():
    a = blank()
    a[2:6, 2:6] = 0
    a[3, 3] = 1                                       # isolated speck inside a block
    a[0, 10] = 2                                      # isolated speck on background
    o = opts(width=12, height=8, grid='none')
    kept, _ = pa.process_image(np.dstack([PALETTE[a], np.full(a.shape, 255, np.uint8)]), PALETTE, BG, o)
    assert kept[3, 3] == 1 and kept[0, 10] == 2      # off by default: details untouched
    cleaned = pa.remove_isolated(a, BG, len(PALETTE))
    assert cleaned[3, 3] == 0 and cleaned[0, 10] == BG
    assert (cleaned[2:6, 2:6] == 0).all()


def test_isolated_keeps_two_pixel_details():
    a = blank()
    a[4, 4] = a[4, 5] = 3                             # a 2-pixel detail is not isolated
    assert (pa.remove_isolated(a, BG, len(PALETTE)) == a).all()


def test_mode_filter():
    a = np.zeros((7, 7), dtype=np.int64)
    a[3, 3] = 4
    out = pa.mode_filter(a, len(PALETTE), threshold=6, iterations=1)
    assert out[3, 3] == 0
    checker = (np.indices((7, 7)).sum(axis=0) % 2 * 4).astype(np.int64)   # 5-vs-4 everywhere: no 6-of-9 majority
    assert (pa.mode_filter(checker, len(PALETTE), 6, 1) == checker).all()


def test_morphological_open_and_close():
    a = blank(14, 10)
    a[2:8, 2:8] = 1
    a[4, 8] = 1                                       # 1-px spur
    a[5, 5] = BG                                      # 1-px hole
    opened = pa.morph_open(a, BG, 'square', 1)
    assert opened[4, 8] == BG and opened[3, 3] == 1
    assert pa.morph_open(a, BG, 'cross', 1)[4, 8] == 1    # a cross can't remove a spur on a flat edge
    closed = pa.morph_close(a, BG, 'cross', 1, len(PALETTE))
    assert closed[5, 5] == 1


def test_min_component():
    a = blank(14, 10)
    a[1:4, 1:4] = 0                                   # 9 px
    a[7, 10] = a[7, 11] = 2                           # 2 px
    out = pa.remove_small_components(a, BG, min_size=3)
    assert (out[1:4, 1:4] == 0).all() and out[7, 10] == BG and out[7, 11] == BG


def test_label_components_connectivity():
    m = np.zeros((4, 4), dtype=bool)
    m[0, 0] = m[1, 1] = True
    assert len(pa.label_components(m, 8)[1]) - 1 == 1
    assert len(pa.label_components(m, 4)[1]) - 1 == 2


# --------------------------------------------------------------------------- placement

@pytest.mark.parametrize('align,expected', [(('left', 'top'), (0, 0)), (('right', 'bottom'), (7, 4)),
                                            (('center', 'middle'), (3, 2))])
def test_alignment(align, expected):
    small = np.zeros((4, 5), dtype=np.int64)
    out = pa.place_on_canvas(small, BG, (12, 8), align, (0, 0), trim=False, overflow='error')
    ys, xs = np.nonzero(out != BG)
    assert (xs.min(), ys.min()) == expected


def test_offset_trim_and_overflow():
    a = blank(10, 6)
    a[3:5, 6:8] = 0
    out = pa.place_on_canvas(a, BG, (10, 6), ('left', 'top'), (1, 0), trim=True, overflow='error')
    assert out[0, 1] == 0 and out[1, 2] == 0 and out[0, 0] == BG
    with pytest.raises(pa.PixelArtError):
        pa.place_on_canvas(np.zeros((3, 20), dtype=np.int64), BG, (10, 6), ('left', 'top'), (0, 0), False, 'error')
    cropped = pa.place_on_canvas(np.zeros((3, 20), dtype=np.int64), BG, (10, 6), ('left', 'top'), (0, 0), False, 'crop')
    assert cropped.shape == (6, 10)


# --------------------------------------------------------------------------- temporal consistency

def test_temporal_reverts_flicker_keeps_movement():
    base = blank(16, 10)
    base[2:8, 2:6] = 0                                # a stationary block
    frames = []
    for t in range(6):
        f = base.copy()
        f[5:8, 8 + t:11 + t] = 3                      # a 3×3 block that moves right each frame
        frames.append(f)
    frames[2][0, 15] = 1                              # one-pixel flicker
    frames[4][3, 3] = 2                               # one-pixel flicker inside the static block
    out, reverted = pa.temporal_consistency(frames, min_region=2)
    assert out[2][0, 15] == BG and out[4][3, 3] == 0
    for t in range(6):                                # movement preserved
        assert (out[t][5:8, 8 + t:11 + t] == 3).all()
    assert reverted[2] == 1 and reverted[4] == 1 and sum(reverted) == 2


def test_temporal_reference_frame():
    a, b = blank(), blank()
    b[1, 1] = 0
    out, _ = pa.temporal_consistency([a, b], min_region=2, reference=0)
    assert out[1][1, 1] == BG


# --------------------------------------------------------------------------- export and validation

def test_upscale_and_transparency():
    a = blank(3, 2)
    a[0, 0] = 0
    big = pa.upscale(PALETTE[a], 4)
    assert big.shape == (8, 12, 3) and (big[:4, :4] == PALETTE[0]).all()
    t = pa.to_transparent(a, PALETTE, BG)
    assert set(np.unique(t[..., 3]).tolist()) == {0, 255}
    assert t[0, 0, 3] == 255 and t[1, 1, 3] == 0 and tuple(t[1, 1, :3]) == (0, 0, 0)


def test_sequence_naming():
    assert pa.sequence_name('idle-01') == 'idle'
    assert pa.sequence_name('walk_12') == 'walk'
    assert pa.sequence_name('frame3') == 'frame'
    assert sorted(['f10', 'f2', 'f1'], key=pa.natural_key) == ['f1', 'f2', 'f10']


def make_frames(folder: Path, n=4, pitch=4, seed=10):
    folder.mkdir(parents=True, exist_ok=True)
    base = random_logical(40, 12, seed=seed, bg_fraction=0.5)
    base[10:12, 36:40] = BG                           # bottom-right corner left empty (used by --reserve)
    for i in range(n):
        f = base.copy()
        f[1:3, 30 + i:32 + i] = 5                     # a small moving block
        save(render(f, pitch), folder / f'clip-{i + 1:02d}.png')
    return base


def test_cli_end_to_end(tmp_path):
    src = tmp_path / 'in'
    make_frames(src)
    out = tmp_path / 'out'
    code = pa.main(['-i', str(src), '-o', str(out), '--width', '40', '--height', '12', '--scale', '4',
                    '--remove-background', '--validate', '--preview', '--temporal', '--quiet',
                    '--reserve', '38,10,39,11'])
    assert code == 0
    for d in ('native', '4x', 'transparent', 'transparent-4x', 'previews'):
        assert (out / d).is_dir()
    names = sorted(p.name for p in (out / 'native').iterdir())
    assert names == [f'clip-{i:02d}.png' for i in range(1, 5)]          # filenames preserved
    assert (out / 'previews' / 'contact-sheet.png').exists()
    assert (out / 'previews' / 'clip.gif').exists()
    assert (out / 'previews' / 'clip-01-compare.png').exists()
    gif = Image.open(out / 'previews' / 'clip.gif')
    assert gif.n_frames == 4
    report = json.loads((out / 'report.json').read_text())
    assert report['validation']['failed'] == 0
    assert Image.open(out / '4x' / 'clip-01.png').size == (160, 48)


def test_cli_is_deterministic(tmp_path):
    src = tmp_path / 'in'
    make_frames(src)
    args = ['-i', str(src), '--width', '40', '--height', '12', '--remove-background', '--quiet']
    assert pa.main(args + ['-o', str(tmp_path / 'a')]) == 0
    assert pa.main(args + ['-o', str(tmp_path / 'b')]) == 0
    for sub in ('native', '4x', 'transparent'):
        for p in (tmp_path / 'a' / sub).iterdir():
            assert p.read_bytes() == (tmp_path / 'b' / sub / p.name).read_bytes()


def test_inputs_are_never_modified(tmp_path):
    src = tmp_path / 'in'
    make_frames(src)
    before = {p.name: p.read_bytes() for p in src.iterdir()}
    assert pa.main(['-i', str(src), '-o', str(tmp_path / 'out'), '--width', '40', '--height', '12', '--quiet']) == 0
    assert {p.name: p.read_bytes() for p in src.iterdir()} == before
    assert pa.main(['-i', str(src), '-o', str(src), '--width', '40', '--height', '12', '--quiet']) == 2


def test_validation_catches_problems(tmp_path):
    src = tmp_path / 'in'
    make_frames(src, n=2)
    out = tmp_path / 'out'
    assert pa.main(['-i', str(src), '-o', str(out), '--width', '40', '--height', '12', '--quiet',
                    '--remove-background']) == 0
    # tamper: an off-palette pixel and a non-uniform block
    n = np.asarray(Image.open(out / 'native' / 'clip-01.png')).copy()
    n[0, 0] = (1, 2, 3)
    Image.fromarray(n).save(out / 'native' / 'clip-01.png')
    s = np.asarray(Image.open(out / '4x' / 'clip-02.png')).copy()
    s[1, 1] = (9, 9, 9)
    Image.fromarray(s).save(out / '4x' / 'clip-02.png')
    checks = pa.validate_outputs(out / 'native', out / '4x', out / 'transparent', ['clip-01', 'clip-02'], PALETTE,
                                 (40, 12), 4, KEY, reserve=[(0, 0, 39, 11)], identical=[('clip-01', 'clip-02')])
    failed = {c.name for c in checks if not c.ok}
    assert 'clip-01: palette only' in failed
    assert 'clip-02: every 4×4 block uniform' in failed
    assert any('reserved area' in f for f in failed)
    assert 'clip-01 identical to clip-02' in failed


def test_validate_exit_code_on_failure(tmp_path):
    src = tmp_path / 'in'
    make_frames(src, n=2)
    code = pa.main(['-i', str(src), '-o', str(tmp_path / 'out'), '--width', '40', '--height', '12', '--quiet',
                    '--validate', '--expect-identical', 'clip-01,clip-02'])
    assert code == 1


@pytest.mark.parametrize('extra,message', [
    (['--grid', 'banana'], 'grid'),
    (['--scale', '0'], 'scale'),
    (['--palette', '#zzzzzz'], 'hex'),
    (['--align', 'diagonal,top'], 'align'),
    (['--width', '30'], 'canvas'),
])
def test_cli_errors(tmp_path, capsys, extra, message):
    src = tmp_path / 'in'
    make_frames(src, n=1)
    args = ['-i', str(src), '-o', str(tmp_path / 'out'), '--quiet', '--width', '40', '--height', '12'] + extra
    assert pa.main(args) == 2
    assert message in capsys.readouterr().err.lower()


def test_cli_missing_input_and_non_empty_output(tmp_path, capsys):
    assert pa.main(['-i', str(tmp_path / 'nope'), '-o', str(tmp_path / 'o')]) == 2
    src = tmp_path / 'in'
    make_frames(src, n=1)
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'keep.txt').write_text('x')
    assert pa.main(['-i', str(src), '-o', str(out), '--width', '40', '--height', '12', '--quiet']) == 2
    assert 'overwrite' in capsys.readouterr().err
    assert pa.main(['-i', str(src), '-o', str(out), '--width', '40', '--height', '12', '--quiet', '--overwrite']) == 0
