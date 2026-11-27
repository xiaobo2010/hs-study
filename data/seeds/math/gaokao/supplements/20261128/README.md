# Math gaokao supplements · 20261128

This directory is the durable provenance bundle for two datasets.

- `legacy31_20261128.jsonl` — frozen legacy 31-record delta, **already applied in production**.
- `questions_20261128_editorial.jsonl` — 869-record editorial candidate, **not applied**.
  It requires the estimated-difficulty app contract and deployment of the two q16 SVGs.

The original 869 records remain `pending` with unknown scoring. Old data is immutable
and is not rewritten by this directory.

License for the dataset: **CC BY-SA 4.0**. The q16 figures are original algorithmic
MathLab redraws, not upstream official artwork and not PDF crops; their geometry
evidence is the stored TikZ source recorded in the audit files.

## Datasets

| File | Records | Bytes | SHA-256 | Status |
|---|---:|---:|---|---|
| `legacy31_20261128.jsonl` | 31 | 88644 | `3eb779bd9665e8103b7c3d362ff91407be057410125ef412c49fcf47a36278c0` | applied in production |
| `questions_20261128_editorial.jsonl` | 869 | 4127080 | `40d6921f404f052ca3e925897927d72d0ab489aa9d2a1a0f08fbb48f2ed2b716` | candidate, not applied |

Base release: `../../release/questions_20261123_release.jsonl`
SHA-256 `487544f598ce9ff3782883ae4566a35d2d62663b8cf8954e4a11e22a7ef7881e` (869 records).

## Difficulty inputs

| File | Bytes | SHA-256 |
|---|---:|---|
| `difficulty_scores_20261128.json` | 33724 | `cfd109de75ac71de3a2d2cb6cf5dfff72d37d27bc4c3e63a60709166faee7359` |
| `difficulty_estimates_20261128.json` | 399041 | `d930d16b5fe74fc3c296466d1986fd3767f8a0f0b135aa963b88a215449d0baf` |

Scores are 1..3 question-position heuristic estimates, not official difficulty.
`official=false`, `confidence=low`; each record's `stem.difficulty_source` carries the
method string and per-row signals (max 141 chars).

## Figures

Counts over the editorial dataset: `ready=2 pending=227 missing=4` (total 233).
No SVG duplicate is stored here; deploy from these public paths.

| Deploy path | SHA-256 |
|---|---|
| `/math/figures/editorial/2023/new-2/q16-stem.svg` | `0274dfcbc408065cf40202f77da78a21fde36be349b5534fb1f10eef5653bbf9` |
| `/math/figures/editorial/2023/new-2/q16-solution.svg` | `eae77efbd2c4616bc41166c273a03f55c92b7b85bcaf5faaa2112234c673f278` |

## Build / reproduce

```bash
cd /home/xiaobo2010/hs-study
backend/.venv/bin/python data/seeds/math/gaokao/supplements/20261128/build_editorial.py \
  --output /tmp/opencode/editorial-repro.jsonl
# EXIT=0, sha256 40d6921f404f052ca3e925897927d72d0ab489aa9d2a1a0f08fbb48f2ed2b716
cmp /tmp/opencode/editorial-repro.jsonl \
  data/seeds/math/gaokao/supplements/20261128/questions_20261128_editorial.jsonl
```

`build_editorial.py` accepts `--repo-root`, `--release`, `--legacy`, `--scores`,
`--estimates`, `--output` and `--expected-sha`. Defaults resolve relative to this
directory and the repository. It does not read or copy SVG assets.

## Validation and audit

| File | Bytes | SHA-256 |
|---|---:|---|
| `editorial_validation.json` | 1681 | `8847d35ae37ee26ec7f0cd2aff59b4f34063fc6533fd0e3ddb2767d2bc2c9e35` |
| `audit/legacy31_validation.json` | 12113 | `35c33653d00e7f132d14918af2cbc8784e7109ab9c20005a2bb408517724cb94` |
| `audit/independent_review_legacy31.md` | 23744 | `b312214682c3de73f0813d32363c725c2c60f3639ecac1295d25ca4c91b5906b` |
| `audit/q16_REPORT.md` | 6175 | `57e38b3bd11dde4fca7d7b286a6c9cfd625c86c36e4b8040afef0e56a8b870e2` |
| `audit/q16_VISUAL_REVIEW.md` | 1879 | `647fd7e9e421c2478eb25316f8bbd954e331b5c4e135f0c57ff52f51359764a1` |
| `audit/q16_validation.json` | 13770 | `e7aafa40a93df69b2d6881f4bf6f2c17211b1582e6332284a45079cc754eede0` |

The independent review file contains Appendix A, the frozen `3eb779bd…` certification.
The q16 visual review records the observer PASS on four PNGs; the q16 render validation
records 126/126 checks. The editorial validator records `ok=true` for 869/869 schema,
boundary, hash and figure-count checks.

`manifest.json` carries the same hashes with relative paths and the deployment
preconditions. This bundle does not claim any production status for the editorial
candidate.
