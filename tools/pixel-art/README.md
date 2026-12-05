# pixel_art.py

Turns raster images into clean, grid-aligned pixel art. Every step is a deterministic
mathematical operation. The tool knows nothing about specific characters or shapes, and it
never edits your input files.

## Setup

```sh
cd tools/pixel-art
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Example

```sh
.venv/bin/python pixel_art.py \
  --input  ../../art/tux-frames/ \
  --output ../../art/processed-frames/ \
  --width 345 --height 80 --scale 4 \
  --palette kitty --key-color "#FF00FF" \
  --remove-background --validate --preview
```

Run `.venv/bin/python pixel_art.py --help` for every option.

## What it does, in order

1. **Load.** Reads PNG, JPEG, WebP, GIF (first frame), BMP or TIFF. Source pixels with alpha below `--alpha-threshold` count as background.
2. **Grid.** `--grid auto` (the default) finds the source's pixel pitch and phase.
   - If the source is an exact integer multiple of the canvas size, that multiple is used.
   - Otherwise, a Fourier scan of the edge profile finds the pitch. Fractional pitches like 7.6 work.
   - `--grid 4` (or any number) sets the pitch yourself, and `--grid-offset X,Y` sets the phase.
   - `--grid none` means the input is already at logical size.
   - If detection is unsure (below `--min-confidence`), the run stops rather than guessing.
3. **Sample.** Each grid cell becomes one logical pixel: the palette color held by most source pixels in the central `--sample-fraction` of the cell. This is the grid correction, and it ignores antialiased edges and noise.
4. **Quantize.** Picks the nearest palette color by perceptual distance: `--metric ciede2000` (the default), `lab` or `rgb`.
5. **Clean up.** These are all off by default, because each one can remove intentional detail:
   - `--remove-isolated`: a pixel with no same-colored neighbor takes its neighbors' majority color.
   - `--denoise`: a 3×3 majority filter (`--denoise-threshold` votes out of 9, `--denoise-iterations`).
   - `--open N` / `--close N`: morphological opening and closing of the foreground (`--morph-shape cross|square`).
   - `--min-component N`: removes foreground islands smaller than N pixels.
6. **Place.** Positions the result on the canvas with `--align H,V`, `--offset DX,DY`, `--trim` and `--overflow error|crop`.
7. **Animation** (`--temporal`). Each frame is compared to the per-pixel mode across frames, or to `--temporal-reference NAME`. Connected differences smaller than `--temporal-min-region` pixels count as flicker and are reverted; larger ones count as movement and are kept.
8. **Export** to the output folder. File stems are preserved.
   - `native/`: the logical-size PNGs.
   - `4x/` (or your `--scale`): nearest-neighbor upscales.
   - `transparent/` and `transparent-4x/`, with `--remove-background`: the key color becomes alpha 0 and everything else alpha 255. Edges are never partly transparent.
9. **Previews** (`--preview`), written to `previews/`:
   - `contact-sheet.png`: every frame on one sheet.
   - `<name>-compare.png`: before and after, side by side.
   - `<sequence>.gif`: an animation per sequence, grouping frames like `idle-01`, `idle-02` into `idle.gif` at `--gif-fps`.
10. **Validation** (`--validate`) checks every output:
    - the native and scaled sizes, and that every scale×scale block is a single color;
    - that only palette colors appear;
    - that transparency is all-or-nothing, with no opaque key color left over;
    - that any `--reserve X0,Y0,X1,Y1` areas are empty;
    - that any `--expect-identical A,B` frame pairs are pixel-identical.

    Results go to `validation.txt` and `report.json`. The exit code is 1 if anything fails.

Exit codes: 0 success, 1 validation failed, 2 bad input or options.

## Tests

```sh
.venv/bin/python -m pytest -q
```

The tests use only synthetic images: seeded random blocks of palette colors, rendered onto known grids and
then disturbed with noise, blur, transparency and flicker.
