# How the engine works: features and flow

What the engine does, step by step: how a label is made, and how a phone photo of it is checked.
Tracker task TEC-6. Written from the code at the `ai_engine` repo's first commit (December 2026).

For a hands-on view of the colour-matrix steps, open [colour-matrix-flow.html](colour-matrix-flow.html)
in a browser: it runs the label maths live, with a demo key, and simulates a photo you can blur,
tilt and damage.

[ENGINE_MAP.md](ENGINE_MAP.md) is an older map of the first version of this code, kept for history.

## 1. What the engine is for

A label carries a **copy-detection pattern**: a fine random pattern drawn from a secret number
(the seed). Printing loses a little of its detail; copying a print loses much more. The engine:

1. **makes** a label: draws the pattern from a seed and the codes that let a photo find that seed;
2. **checks** a photo: reads the codes, rebuilds the original pattern from the seed, lines the photo
   up with it, and scores how much of the fine detail survived.

The engine answers "how closely does this print match its original". Whether that means the label
is registered, withdrawn or never printed is decided by the server (`backend`, `scan_result.py`),
from the code's status. The engine never stores anything and never reads a database or a key: the
caller gives it `PATTERN_LOOKUP`, `MATRIX_KEY_LOOKUP` and `MATRIX_SEED_CHECK` (see the README).

## 2. Features

| Feature | Module | What it does |
|---|---|---|
| Pattern generation | `cdp_engine.generate_pattern` | A 512 × 512 pattern from a seed, with four corner markers for alignment |
| Classic label | `cdp_engine` (`split_seed_for_dm`, `draw_auth_block_opencv`) | Pattern plus two 8 × 18 Data Matrix codes carrying the scrambled seed |
| Colour-matrix label (NH-C1) | `matrix_core`, `matrix_code`, `matrix_label` | Pattern plus two 8 × 18 red/green/blue grids carrying the label number and a signature; the seed comes from the grids under a server key. In testing |
| Colour-grid reader | `matrix_reader` | Finds and reads both grids in a photo, colour by colour |
| Photo check | `cdp_engine.verify_pattern` | The full check: find codes, recover seed, align, judge photo quality, score, verdict |
| Calibration | `calibration` | Fits a better decision rule from labelled test scans |
| Analytics | `cdp_analytics` | Per-block scores, heatmaps and a PDF report of one check |
| Seal band | `seam_band` | A fixed bar drawing across a pack's opening, for the seal check |
| Data Matrix colours | `dm_color_config` | Module colours for classic labels |

## 3. The printed label

Both formats share one layout: a 762 × 762 pixel "auth block" with the pattern (504 × 504) in the
lower left and two code blocks (504 × 224 each, 28-pixel modules), one above the pattern and one to
its right (turned 90°). Printed at 7.5 mm or 15 mm across. The pattern image itself is made at
512 × 512 and checked at that size.

```
 ┌──────────────────────┐
 │   top code (8 × 18)  │
 ├──────────────────────┼───┐
 │                      │ r │
 │       pattern        │ i │
 │      (504 × 504)     │ g │
 │                      │ h │
 │                      │ t │
 └──────────────────────┴───┘
```

### 3.1 The pattern

`generate_pattern(seed)` draws three layers and blends them, then adds four corner markers:

1. **Grating:** a frequency-modulated wave whose base frequency, modulation frequency and depth
   come from the seed. Fine lines like these are what a copier smears first.
2. **Random blocks:** a grid of 16 × 16-pixel blocks, each a random grey from the seed.
3. **Colour shifts:** small random red/green/blue changes per block, from the seed.
4. **Fiducials:** a white disc in a black ring at each corner, used to fine-tune alignment.

Every random number comes from a NumPy random generator seeded from the seed and a fixed number per
layer, so the same seed always gives the same pattern, pixel for pixel. That is what lets a check
rebuild the original without storing any image.

### 3.2 Classic label: the seed in two Data Matrix codes

The seed is a number below 2³¹. `split_seed_for_dm`:

1. scrambles it with a 4-round Feistel cipher under `CDP_FEISTEL_KEY` (so the printed codes don't
   show the seed directly);
2. writes the 32-bit result as 7 Base32 characters and adds a weighted check character;
3. splits the 8 characters into two shares of 4, one per Data Matrix code (8 × 18 modules each).

A photo must read both codes to rebuild the seed. Seeds whose two shares would read as another
valid seed if swapped are never issued.

### 3.3 Colour-matrix label (NH-C1): label number, signature and seed in two colour grids

Each grid block is 8 × 18 modules: a solid black border around 6 × 16 = 96 cells, each red, green
or blue (−1, 0, +1). Six cells per grid are fixed **pilots** (two of each colour) used to learn the
colours in a photo. That leaves 180 data cells in the two grids together.

**What the grids carry (`matrix_code.encode_grids`):**

1. 7 bytes of payload: a header byte (format number in the top four bits, key version in the
   bottom four), the 4-byte label number, and a 2-byte signature: the first 2 bytes of an HMAC of
   header and label number under the server key.
2. 23 Reed–Solomon parity bytes (the same arithmetic as QR codes), so up to 11 wrong bytes, or 23
   known-missing bytes, can be repaired. 30 bytes in all.
3. Each byte is mixed with a fixed public mask, then turned into six base-3 digits, one per cell.

**The seed (`matrix_core.derive_seed`, `matrix_code.matrix_seed`):** the two grids are treated as
two walls that meet at a corner. Every place where a cell in the top grid and a cell in the same
row of the right grid have the same "depth" (each colour maps to a depth, differently on each
wall) is a crossing point. The seed is HMAC-SHA256, under the server key, over both grids and
their crossing points: 32 bytes. Without the key nobody can compute the seed, so nobody can draw
the matching pattern, even with a perfect photo of the grids.

The 32-byte seed is cut into eight 32-bit words, which seed the pattern's layers (adapter A1,
`matrix_code.pattern_words`).

## 4. The photo check (`verify_pattern`)

```mermaid
flowchart TD
    P[Photo] --> CM{Colour grids found?}
    CM -- yes --> R[Read both grids: matrix_reader]
    R -- no colour --> A1[Answer: colour_missing]
    R -- unreadable --> A2[Answer: retake]
    R -- read --> D[Repair with Reed-Solomon, check signature]
    D -- fails --> A3[Answer: no match]
    D -- ok --> L[Look up label, rebuild seed under key, check stored seed hash]
    L -- mismatch --> A3
    L -- ok --> AL[Align from the grids' corners]
    CM -- no --> DM[Read both Data Matrix codes]
    DM -- fails --> A4[Unable to verify]
    DM -- ok --> S[Recover seed, look up its block size]
    S --> AL2[Align from the codes' corners]
    AL --> F[Fine-align with the corner markers]
    AL2 --> F
    F --> Q{Photo good enough?}
    Q -- no --> A2
    Q -- yes --> REF[Rebuild the original pattern from the seed]
    REF --> T[Four scores]
    T --> V[Verdict: AUTHENTIC, SUSPICIOUS or COUNTERFEIT]
```

### Step 0: colour grids first (`_matrix_front`)

`matrix_reader.read_grids` looks for two solid, dark 18:8 blocks:

1. **Locate:** find dark quadrilaterals about 18:8 in shape, in an "ink" image where black, red,
   green and blue all count as ink. Refine the corners by fitting a line to each side.
2. **Check:** straighten each to 18 × 8 modules. Read it only if nearly every cell is ink and its
   border is dark on all four sides, judged against the block's own darkest modules. A Data Matrix
   is half bare paper and has alternating "clock" edges, so classic labels fall through to their
   own reader.
3. **Pair:** tell the top block from the right one by their position and handedness.
4. **Sample:** the median colour of the central half of each cell.
5. **Colour:** scale each grid between its black border and the paper beside it; start the red,
   green and blue centres from the pilot cells, refine with two k-means steps, and give each cell
   the nearest colour. Cells close to two colours are marked weak and passed to Reed–Solomon as
   erasures; glare or far-off cells stay unread. No cell is ever guessed.
6. **No colour:** if the pilots hardly differ in colour (a black-and-white copy), report
   `colour_missing` instead of misreading.

Then `matrix_code.decode_grids` repairs the bytes, checks the signature with the key for the
grids' key version, and returns the label number. The engine looks the label up
(`PATTERN_LOOKUP`), rebuilds the 32-byte seed under the key, and asks the caller whether it
matches the seed hash stored when the label was issued (`MATRIX_SEED_CHECK`).

| Stops with | When | The server tells the shopper |
|---|---|---|
| `grids_unreadable`, `align_failed`, or a failed repair of weak colour | Grids found but not readable | Retake |
| `colour_missing` | No colour in the grids | Not confirmed |
| `uncorrectable`, `bad_tag`, `unknown_id`, `format_mismatch`, `key_mismatch`, `seed_mismatch` | Grids readable but not a label issued under our key | Not registered |

A photo with no colour grids goes on to the classic steps.

### Step 1: classic seed recovery (`extract_seed_from_image`)

Reads both Data Matrix codes with zxing-cpp, trying four kinds of preprocessing with four
binarisers, then libdmtx if needed. The search stops after 8 seconds (libdmtx after 6), so a bad
photo can't hang the server. The two shares give back the seed; if both codes are found but their
order is unclear, the seed that is registered wins. The pattern's block size is then looked up by
seed (`PATTERN_LOOKUP`), because the pattern must be rebuilt exactly as it was made.

### Step 2: alignment

1. **Rough crop:** from the codes' (or grids') positions, find where the pattern sits.
2. **Align-then-crop:** the exact corners of both code blocks give one perspective transform that
   warps the photo straight onto the canonical 512 × 512 pattern, undoing tilt.
3. **Fine alignment:** the four corner markers are found in the crop and a second, small correction
   is applied.

### Step 3: is the photo good enough? (`assess_capture_quality`, `pattern_blur_fit`)

On the aligned crop, the engine checks brightness, glare, distance (pixels per printed module) and
sharpness. For colour-matrix labels, sharpness is measured against the pattern itself: the engine
blurs the rebuilt reference until it best matches the photo, and reads off how much blur that took,
in pattern blocks. The photo is unclear when the match is below 0.50 or the blur is above 0.30
blocks; this works the same whatever the phone's resolution.

Any of very dark, low light, blurry, overexposed or too far gives `retake_requested` with the
reasons. A retake is not a verdict.

### Step 4: rebuild the reference

`regenerate_reference` draws the original pattern again from the seed and block size, in memory.
Nothing is read from disk.

### Step 5: four scores

The corner markers are masked out of both images so they add nothing. Each score is 0 to 1:

| Score | Weight | What it measures |
|---|---|---|
| Moiré | 0.65 | Whether the fine, high-frequency detail of the pattern matches the reference. Copying loses this first |
| Gradient | 0.15 | Whether the spread of edge strengths (a histogram of Sobel gradients) matches |
| Colour | 0.10 | Whether colour differences between channels, colour variety and pixel values stay close to the reference |
| Correlation | 0.10 | Block-by-block correlation with the reference, favouring fine scales |

### Step 6: verdict

The weighted sum gives `AUTHENTIC` at 0.65 or more, `SUSPICIOUS` from 0.45, and `COUNTERFEIT`
below. The result also carries every score, the capture quality, the colour-grid read, and the
working images (cropped, aligned, reference, detection overlay, markers).

The server may then let a published calibration model replace this verdict, and in every case
limits the answer by the code's status.

## 5. What is known to be weak

These come from the code's own notes and from field tests in December 2026.

- **Thresholds are not calibrated on real copies.** The 0.65 and 0.45 lines were fitted on a small
  set (5 phones, 38 genuine and 9 counterfeit cases). The moiré margin between genuine and some
  counterfeits is negative on that set. Some well-aligned counterfeits score in the genuine range.
  The calibration bench exists to set them properly.
- **Print resolution matters.** Labels printed at 600 dpi scan; the same labels at 1200 dpi fail
  only the pattern score (about 0.61–0.64).
- **Blur can raise the score.** In field tests blurrier photos scored higher on the copy check,
  which is why sharpness is now judged before scoring.
- **Resolution:** a 7.5 mm pattern photographed by a phone carries roughly 200–250 real pixels;
  scoring at 512 adds detail that was never in the print.

## 6. Where each step lives

| Step | Function |
|---|---|
| Make a pattern | `cdp_engine.generate_pattern` |
| Classic codes | `cdp_engine.split_seed_for_dm`, `recombine_seed_from_dm`, `generate_cropped_dm`, `draw_auth_block_opencv` |
| Colour-matrix grids | `matrix_code.encode_grids`, `matrix_code.matrix_seed`, `matrix_code.pattern_words`, `matrix_label.render_auth_block` |
| Check a photo | `cdp_engine.verify_pattern` |
| Read colour grids | `matrix_reader.read_grids`, `matrix_code.decode_grids` |
| Find classic codes | `cdp_engine.extract_seed_from_image`, `decode_dm_zxing` |
| Align | `cdp_engine.align_crop_from_quads`, `align_crop_by_dm_corners`, `fine_align_via_fiducials` |
| Judge the photo | `cdp_engine.assess_capture_quality`, `pattern_blur_fit` |
| Rebuild the reference | `cdp_engine.regenerate_reference` |
| Score | `cdp_engine.test_moire_detection`, `test_color_analysis`, `test_prng_correlation`, `test_gradient_energy` |
| Report | `cdp_analytics.render_full_report_pdf` |
