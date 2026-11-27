# REPORT — q16 editorial figures (render correctness + reproducible source)

Owner lanes: parent = math/record geometry + manifest; me = render correctness +
reproducible source + screenshots. No production publish. All assets local & reviewable.

## Status

DONE, pending the required parent-side observer visual review (see "Required next step").

Assets placed (new files only, nothing else in repo touched; hashes updated after the
2026-11-27 XML-comment removal — old → new):

- `public/math/figures/editorial/2023/new-2/q16-stem.svg`
  sha256 `1fa9ecb78a1ef37ffaf47108a4928bc27c6d97a8ce6515821a97bd618a8cafc8` → `0274dfcbc408065cf40202f77da78a21fde36be349b5534fb1f10eef5653bbf9`
- `public/math/figures/editorial/2023/new-2/q16-solution.svg`
  sha256 `9a08e2576dc42ee437e209964d9fd9a560e8af7f7208d70029cb724bb7a12079` → `eae77efbd2c4616bc41166c273a03f55c92b7b85bcaf5faaa2112234c673f278`

(identical bytes to `out/*.svg` in this evidence dir; `out/SHA256SUMS` covers all outputs)

Records/manifest/`data/` untouched — parent owns any figure-ref/alt/status edits.

## Source geometry: PROVABLE (so candidates were placed in public/, not held in temp)

Evidence chain:

1. `img_repaint/2023/new_gaokao_paper_2/q16_fig1.tex` sha256 = `d78d20ad…e36f814` —
   byte-identical to the stem figure entry's `sha256` in
   `data/seeds/math/gaokao/release/questions_20261123_release.jsonl` (source_key
   `gaokao-math:2023:new-2:q16`); solution fig `q16_solution_fig1.tex` sha256 =
   `84294f4a…be78bad` also matches its record entry.
2. Those TikZ coordinates match the analytic constants to 8 decimals
   (A=0.65449847=5π/24, B=1.17809725=3π/8, tick=2.0943951=2π/3, C=2.2252948=17π/24).
3. Independent math confirmation (in `out/validation.json`, `math:*`):
   - f(A)=f(B)=1/2, A rising / B falling, |AB|=π/6 exactly — same horizontal line y=1/2
   - f(2π/3)=0, f'(2π/3)=+4 → **rising zero** tick at x=2π/3, right of B (as in the fig)
   - parent's "lobe after 2π/3" numbers confirmed: 17π/24 (rising) & 7π/8 (falling),
     distance π/6 — but the trusted TikZ puts A,B on the **first** peak lobe (5π/24, 3π/8),
     which is what both figures show; C=17π/24 (A+one period) appears in the solution fig
   - f(π)=−√3/2 (record only; NOT drawn/written anywhere in the figures)

Method: **original algorithmic MathLab draw** — `src/lib/math-lab.ts buildPlotSvg` samples
`sin(4*x-2*pi/3)` and `0.5`; labels injected algorithmically from exact constants via the
same sx/sy mapping. No PDF crop, no TikZ path tracing (TikZ = geometry evidence only).
Deterministic: fixed clip ids, toFixed(3), double-run byte-identical (`cmp` verified).

## Validation results (I own these)

- `bash run.sh` → all green
- numeric/structure/leak: **126/126 checks pass** (`out/validation.json`):
  - drawn curve vs analytic sin(4x−2π/3): max error **6.7e-6 data units**
  - y=1/2 path flat at y=1/2 across full width; curve monotone in x, spans full window
  - every path non-empty, bbox non-empty and inside canvas (curve bbox 26..374 × 54..204)
  - A/B/C markers verified on-curve and at exact sx/sy positions; all annotation roles
    present and nothing extra (annotation-set exact for both files)
  - STEM leak scan over visible text + title + desc + comment: clean (no sin/4x/ω/φ/√3/
    0.866/f()/answer tokens). STEM visible text is only: 1, 2, 2π, 3, A, B, O, x, y.
    Solution contains the formula `y = sin(4x − 2π/3)` (allowed there).
- strict XML parse (ElementTree) + unsafe-markup scan: no script/foreignObject/image/use/
  style/href/on*/external url(); single fixed clipPath per file; role="img" + title + desc
- render to PNG with existing local `rsvg-convert` (no install): OK; PIL ink checks pass
- screenshots: `out/q16-{stem,solution}-{1x,2x}.png` (1x = the 390px legibility target)

## My visual review (done) + fixes applied

- 2π/3 tick was swallowed by the curve's zero crossing → now a straddling axis tick
  (visible at 390px); point dots enlarged to r=3 for mobile.
- `1/2` stacked fraction bar merges into the y=1/2 line at the axis (clean, intentional);
  label masks prevent gridline bleed-through; no collisions/clipping found at 1x or 2x.

## Required next step (parent)

Parent-side **observer visual review is required after render** — I could not spawn the
observer from a subagent (depth limit). Please review these four renders:

- `/tmp/opencode/hs-math-q16-20261127/out/q16-stem-1x.png` (390px legibility)
- `/tmp/opencode/hs-math-q16-20261127/out/q16-stem-2x.png`
- `/tmp/opencode/hs-math-q16-20261127/out/q16-solution-1x.png`
- `/tmp/opencode/hs-math-q16-20261127/out/q16-solution-2x.png`

If the review demands changes: edit `generate.cjs`, re-run `bash run.sh`, re-copy the two
SVGs (the pipeline is deterministic and self-checking).

## For the parent's record/figure-ref work (suggestions only — not applied)

- paths: `/math/figures/editorial/2023/new-2/q16-stem.svg`, `…/q16-solution.svg`
- alt (leak-safe):
  - stem: `函数曲线与直线 y=1/2 交于 A、B 两点，x 轴标有 2π/3 刻度的示意图`
  - solution: `y=sin(4x−2π/3) 的曲线与直线 y=1/2 交于 A、B、C，A、B 间距 π/6，x 轴标有 2π/3 刻度的示意图`
- provenance label used in the files' metadata: `依据已存解析重绘的示意图（原创算法绘制）` (title/desc;
  geometry is confirmed against the stored TikZ + math, but the figures are redrawn
  schematics, not copies of the official exam artwork — hence the label). The generator's
  XML comment was removed per the no-new-comments instruction; title/desc provenance kept.

## Judgment calls to be aware of

- Solution figure = stored solution fig's **f-panel only** (A, B, C, period segment A→C,
  2π/3 tick) + π/6 dimension; the y=sin x mapping panel was left out per the
  figures_plan.json single-plot spec and the 390px legibility constraint. Say the word if
  the bank wants the two-panel variant.
- Window/framing kept identical to the stored TikZ: x∈[−0.7, 2.9], y∈[−1.4, 1.4].
- No axis arrowheads (framed MathLab canvas look kept); MathLab grid kept as-is; colors
  from `PLOT_COLORS` + MathLab neutrals.
