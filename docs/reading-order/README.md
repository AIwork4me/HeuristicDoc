# HeuristicDoc — Learning to Read Without Reading

**R011 is an engineering-complete, scientifically held study (`RESEARCH_HOLD`).** It asks whether a
Coding Agent can replace a document layout model's reading-order head with transparent CPU
heuristics by running a real failure → hypothesis → code-edit → paired-evaluation loop. The loop
worked and produced strong synthetic results, but the frozen policy did **not** beat XY-Cut or
PP-DocLayoutV4 on the held-out real audit. No new OCR, VLM, layout-model, training, GPU/NPU,
cloud-model or official-scorer call was made.

![One synthetic page across orderings: observed geometry, ground truth, random order, R0, XY-Cut, initial route-D, final V*, and decision basis.](assets/comparison.png)

![Learning curve from the append-only trial ledger.](assets/learning_curve.png)

## The problem

Given a page's candidate layout regions, produce a complete legal reading-order permutation. The
deployed policy may read only anonymous geometry (W0), optional coarse region types (W1), or
non-neural image statistics (W2). It may not read OCR text, labels from the GT, original order,
region IDs with semantic meaning, source names, paths, or model weights. The task is narrower than
document parsing: R011 evaluates only the order of a fixed candidate set, not detection,
recognition, cell extraction, formulas or Markdown quality.

We started from an LLM-generated set of instructions in the Weng heuristic-learning spirit:
feedback must change program structure, every change needs a same-batch before/after comparison,
and failed, rejected or rolled-back versions stay in the ledger. All experiments ran on CPU in one
Coding Agent session; the four routes are therefore marked `SHARED_CONTEXT`, not four independent
agents.

## Why reading order matters

Reading order determines which block precedes which when layout regions are converted into
Markdown or JSON. A row-major scan of a two-column page interleaves columns; a recursive gutter
cut can still misplace a tiny page number that shares a band with a title; a real annotation set
adds jitter, sidebars and page-spanning figures that synthetic columns rarely contain. These are
not cosmetic differences: an order error changes downstream text order, table/caption association
and the perceived correctness of an OCR pipeline even when every character is recognized.

The R006 historical report is the parent interface baseline; its saved PP-DocLayoutV4 boxes and
original order were used read-only. R011 does not claim it improved official OmniDocBench scores.

## What the policy can observe

Every policy receives a strict whitelist object (schema `hd.r011.page.v1`) with page width/height
and shuffled anonymous regions:

- **W0:** `id`, `x0`, `y0`, `x1`, `y1`, optional quadrilateral points.
- **W1:** W0 plus one of ten coarse types (`title`, `text`, `figure`, `table`, `caption`,
  `formula`, `header`, `footer`, `page_number`, `other`).
- **W2:** W1 plus nine transparent non-neural cues (ink ratio, contrast, ink-band count, four
  margin ratios, edge clipping, line-width proxy) extracted from a synthetic proxy or a local
  image with Pillow/NumPy. W2 is a controlled subset (400/100/100 pages in Dev/Regression/Holdout)
  and was not used to select the champion.

The schema rejects unknown fields before a policy runs. Unit tests also permute region order,
rename IDs, change truth-side fields, and insert duplicate/illegal outputs; the judge receives the
ID mapping only on its side. Ten ambiguity pairs have identical candidate evidence in W0/W1/W2 and
different legal GT orders. They are counted as indistinguishable, not as algorithm errors.

## What the coding agent can change

The agent's editable surface is the policy source under
`heuristicdoc/reading_order/policies/` and the supporting evaluator/loop code. It cannot call a
model, train weights, or edit the judge to hide failures. The main loop is implemented in
`scripts/r011/loop.py`:

```text
loop next       # lock current SHA/budget/failure evidence; leave hypothesis fields blank
agent           # read private failure rows, fill hypothesis, probe and expectation
agent edit + git commit
loop evaluate   # reserve budget, evaluate committed child on the same fixed input
loop compare    # paired Fixed/Lost/persistent counts; append an immutable trial
```

The primary synthetic score is the macro mean across W0 and W1 of the per-template-family
equal-weight mean Normalized Order Edit. A candidate is promoted only if the fast-set primary is
strictly lower and a comprehensive Synthetic-Regression set (2,000 pages) is non-regressing.
The full development comparison uses all 10,000 Synthetic-Dev pages. Real-Audit and
Synthetic-Holdout quality was not opened until after the unified freeze.

## Minimal document simulator

The simulator builds a logical tree first (template family, columns/bands, region type, column ID,
logical order), then lays out geometry and renders observation worlds. It adds coordinate jitter,
height variation, missing/duplicate/split/merge boxes, misclassification, inserted regions, local
rotation, narrow gaps, logical/geometric conflicts and title offsets. The official generation plan
consumed **19,020 / 30,000** attempts:

| split | attempts | generated | unique logical pages | W2 variants | template families |
|---|---:|---:|---:|---:|---:|
| Synthetic-Dev | 10,000 | 10,000 | 10,000 | 400 | 11 |
| Synthetic-Regression | 2,000 | 2,000 | 2,000 | 100 | 11 |
| Synthetic-Holdout | 5,000 | 5,000 | 5,000 | 100 | 7 (disjoint templates) |
| Synthetic-Stress | 2,000 | 2,000 | 2,000 | 0 | 11 |
| Synthetic-Ambiguity | 20 | 20 | 20 (10 pairs) | 20 | 10 |

All 12 stress fault classes were observed (126–167 applied pages each; some preconditions are
no-ops). Failed attempts are never refunded. A fixed-seed subset reproduction is available
through `scripts.r011 reproduce --synthetic`.

## Heuristic learning loop

There were **10 append-only trials**: 9 structural edits (8 promoted, 1 rejected) plus 1
policy simplification. Important points:

- Route A started from row-major sorting. Its failures were 819 column-interleaving pages plus 90
  vertical-RTL pages per 1,000-page world. Rewriting to recursive projection-gap cuts dropped
  Order Edit from 0.4873 to 0.0746; a tiny top-region bubble then raised EM from 0.75 to 0.89.
- Trial A3 (using any “wide” region as a separator) fixed 20 pages but lost 97 pages per world,
  mostly sidebars. It was rejected and rolled back. Restricting separators to both-edge-spanning
  boxes fixed 20 and lost 6; route A ends at EM 0.9035 / Order Edit 0.05297.
- Route B replaced greedy local successors with a global vertical-precedence DAG and Kahn
  emission. It reached EM 0.91 and Order Edit 0.05184, with only RTL reversals left.
- Route C used coarse types: page-number anchoring and title-band separators improved W1 to EM
  0.9091, but its W0 fallback remained at EM 0.7508, showing that type information helps this
  route but is not required for geometric layouts.
- Route D used a free one-pass band/column grammar. It matched B at EM 0.91; a simplification
  reduced source bytes from 4,564 to 4,092 while keeping every prediction identical. A locked
  4-page residual probe found tiny bottom captions misclassified as footers; adding narrow-shape
  constraints fixed 4/4 pages in both worlds with unchanged regression predictions.

The full trial ledger is reproduced in `LEARNING_HISTORY.md`. Route champions on complete
Synthetic-Dev (W0/W1, family-equal primary Order Edit):

| route | champion trial | primary OE | EM | CPU P95 ms | source bytes |
|---|---|---:|---:|---:|---:|
| D | C-D-003 | 0.052581 | 0.9091 | 0.131 | 4,216 |
| B | C-B-001 | 0.052616 | 0.9087 | 0.259 | 4,817 |
| A | C-A-004 | 0.052973 | 0.9035 | 0.197 | 4,856 |
| C | C-C-002 | 0.064452 | 0.8300 | 0.196 | 7,327 |

Route D was selected as **Vsim**. The selection was recomputed after simplification and the
residual probe; earlier selection records are archived. Note that source bytes include the
explicit `baselines.py` dependency for route C.

## Baselines

- **R0:** full-page row-major (top, then left) sort. Minimal and deterministic.
- **R1:** independent recursive XY-Cut baseline; the strongest simple geometric comparator.
- **R2 variant:** independently written horizontal-first hierarchical whitespace parser; not a
  copy of the XY-Cut++ code, and labelled a variant everywhere.
- **T:** the frozen PP-DocLayoutV4 teacher order decoded from R006 full-02. It is not deployable as
  a policy because it consumes the model's original order.
- **L1/L2 distinction:** L1 uses human annotation boxes with order stripped; L2 uses saved
  postprocessed V4 boxes, so the conservative interface level is `POST_MERGE_RERANK`.
  `ORDER_FUNCTION_REPLACEMENT` is only a static code-path finding; no 0.9B inference was run.

On Synthetic-Holdout, all 5,000 pages (W0/W1) and a controlled 100-page W2 subset were evaluated
after freezing. Vsim/V* got EM 0.8554 / Order Edit 0.1050 in both W0 and W1 (W2 100: EM 0.86 /
OE 0.1036), versus R1 0.6796 / 0.1242, R2 0.3454 / 0.1876 and R0 0.0 / 0.6159. The remaining
errors are dominated by the 909/10,000 vertical-RTL pages and a small number of template edge
cases; W2 did not add value for this geometry-only policy.

## Learning history

The full table is in [LEARNING_HISTORY.md](LEARNING_HISTORY.md). The key rejected hypothesis is
kept: C-A-003 is a real negative result, and the rollback commit restored C-A-002 rather than
deleting the evidence. The default and code size were only changed after same-batch paired
predictions and a comprehensive regression check. The final `Vsim` commit is
`e705b0c71f69737f331dc29d4a8366c02c7c88b4`; the single real-feedback update produced **V*** at
`113429b23ace307a0ee2a8c37738c5af87b82787`.

## Zero-shot transfer

`freeze --kind vsim --write` locked the Vsim policy and selection record before any Real-Z page
was read. The Real-Z first transfer was then run once and is read-only:

| layer | scope | Vsim EM / OE | R1 EM / OE | T(V4) EM / OE |
|---|---|---:|---:|---:|
| L1 human boxes W0 | 240 pages / 206 sources | 0.5500 / 0.2171 | 0.7042 / 0.0983 | — |
| L2 V4 boxes W0 | 206 pages / 180 sources | 0.0728 / 0.1591 | 0.0777 / 0.0613 | 0.0874 / 0.0167 |

The result is weak and was not used for tuning. `feedback_visibility` is `EXPOSED`. Real-Z L2 had
34 unavailable pages (no usable saved result). The first transfer is a negative zero-shot result,
not a disguised extra validation set.

## Real-world feedback updates

Real-Adapt was used as the only real feedback development role. One real-feedback revision was
attempted and accepted (limit: five):

| view | L1 before | L1 after | L2 before | L2 after |
|---|---:|---:|---:|---:|
| EM | 0.5714 | 0.6155 | 0.0830 | 0.0848 |
| Order Edit | 0.1863 | 0.1617 | 0.1374 | 0.1271 |

The trigger was concrete: on Real-Adapt L1, 62 header/footer, 56 caption and 157 “other” failures
were dominated by raw-y sorting of same-row boxes (headers at y=121/125/133, adjacent figures at
y=751/754, small blocks around y=1555–1560). The policy edit groups vertically overlapping,
horizontally disjoint boxes into rows and reads each row left-to-right inside front matter,
gutter-free bands, columns and bottom furniture. It fixed 32/lost 3 L1 pages and fixed 1/lost 0
L2 pages, with **zero** synthetic-regression prediction changes (primary 0.052639 → 0.052639).
The simulator under-represents such annotation jitter; that gap is recorded rather than hidden.

## Regression analysis

- Paired L1 Real-Adapt update: fixed 32, lost 3, severe lost 0; L2 fixed 1, lost 0.
- Paired synthetic route-A trial A3: fixed 20, lost 97 per world, severe lost 130/2000; rejected.
- D3 residual probe: fixed 8/8 page-worlds, lost 0; comprehensive regression unchanged.
- D2 simplification: identical predictions on fast and regression, source 4,564 → 4,092 bytes.
- The 10 ambiguity pairs remain unresolved under W0/W1/W2; they are excluded from “algorithm
  error” counts but not from the report.

Every `loop compare` records total pairs, fixed, lost, persistent errors, persistent correct,
severe lost and regression rate. The full tables are in the final report and in `results.json`.

## What failed

The decisive failures are kept visible:

1. **Real-Audit L2 W1, V* vs R1:** macro Order Edit delta (HL−R1) = **+0.1069**;
   2,000-draw source-cluster paired 95% CI **[+0.0723, +0.1449]** (worse). `BEAT_XYCUT = FAIL`.
2. **Real-Audit L2 W1, V* vs T (V4):** delta = **+0.1533**; CI **[+0.1122, +0.1969]**.
   `MATCH_V4 = FAIL`, `BEAT_V4 = FAIL`. Only 17 pages are full one-to-one comparable;
   on those, EM drops by **11.76 percentage points**. `MATCH_V4` also fails the pre-registered
   EM-drop ≤1 pp condition.
3. **Real-Audit coverage:** 266 L2 pages / 205 sources were usable; 34 pages were unavailable.
   L1 had 300 pages / 233 sources. These are historical OmniDocBench pages repartitioned into
   locked internal roles, not an unseen external benchmark.
4. **L3 is `NOT_RUN / INSUFFICIENT_REPLAY`:** no proof was established that a reordered region
   set preserves region identity, crops and OCR request identity. No model was loaded to fake
   equivalence, and no official Reading Order score was recomputed.
5. **Chunkr is `UNAVAILABLE`:** its label-bearing metadata/licence download timed out; no Chunkr
   number appears here.
6. **Zero-shot transfer is weak** (see Real-Z above); the one real-feedback update helped but did
   not close the gap. Real-X (453 pages / 17 source components) is excluded from primary tables
   because of missing valid order/image evidence.

## What the policy actually learned

The final V* is a small deterministic geometric parser, not a learned neural function:

1. remove bottom micro-furniture with a narrow-shape guard;
2. treat regions that span both page-side margins as horizontal band separators;
3. order regions above the first separator as top front matter, row-aware;
4. split each band by vertical projection gaps and read columns left-to-right;
5. within a row, detect vertically overlapping horizontally disjoint boxes and sort left-to-right;
6. re-run the same row logic inside columns and bottom furniture;
7. use only page geometry and optional coarse types where the route explicitly allows them.

It learned three real structural lessons from failures: the cost of global row-major scanning,
the danger of an over-broad whitespace separator (the rejected A3 trial), and the value of row
clustering under real annotation jitter (the accepted R-001 update). It did not learn to use W2
visual residuals, to resolve vertical reading direction, or to beat V4 on real boxes.

## Limitations

- The synthetic worlds are readable and verifiable, but their clean column grammar overstates real
  document regularity. The simulator gap is demonstrated by the Real-Adapt update.
- Real-Audit L2 has only 266 available pages and 17 fully comparable pages; the strict EM drop
  estimate is coarse and the CI covers source clusters, not new documents.
- R006 has 1,646/1,651 readable result pages; five missing pages and 34 Real-X role exclusions are
  retained, not silently dropped.
- All 1,651 OmniDocBench pages have been historically exposed by R006–R010; Real-Z/Audit are new
  locked internal roles, not a pristine external test.
- Only one Coding Agent session ran the four routes; independent-agent claims are not made.
- W2 is a controlled subset, only 100 holdout pages; its negative result cannot rule out other
  visual features or another representation.
- L3 official equivalence is not established; the official decision remains `NOT_RUN`.

## Reproduction

All commands are CPU-only and use the committed repository:

```powershell
python -B -X utf8 -m scripts.r011 demo
python -B -X utf8 -m scripts.r011 reproduce --synthetic --output reports/r011/repro_synthetic.json
python -B -X utf8 -m scripts.r011 visualize
python -B -X utf8 -m unittest discover -s tests -p "test_r011_*.py"
```

The full private-data replay and freeze/audit sequence is in [REPRODUCE.md](REPRODUCE.md).
The package contains only synthetic/aggregate artifacts under this folder and `reports/r011/`;
no real image, GT text, raw region ID list, private path, model weight or font file is published.
The interactive offline demo is [assets/interactive.html](assets/interactive.html) and the static
summary is [assets/comparison.png](assets/comparison.png).

## Credits and references

- Jiayi Weng, *Learning Beyond Gradients*:
  <https://trinkle23897.github.io/learning-beyond-gradients/>; source snapshot commit
  `c0def7956d7d6331327e1a376b4a7ea53a10ee59` (no repository licence found; ideas only, no code copied).
- Jiayi Weng, *Beating Neural Nets with Code*: <https://trinkle23897.github.io/beating-neural-nets/>;
  source snapshot commit `ddc91fccf671defefda8c1cdb3f2c64766b1ec75` (no repository licence found; ideas only).
- PP-DocLayoutV4 model card: <https://huggingface.co/PaddlePaddle/PP-DocLayoutV4>
  (Apache-2.0 per HF API metadata; model page body unavailable in this run). PaddleOCR-VL-1.8
  paper: <https://arxiv.org/abs/2612.04209>; official docs:
  <https://www.paddleocr.ai/main/en/version3.x/algorithm/PaddleOCR-VL/PaddleOCR-VL-1.8.html>.
- Local PaddleX 3.8.0 / PaddleOCR-VL-ROCm interfaces were read only; no model was loaded.
- XY-Cut++: <https://arxiv.org/abs/2504.10258> (algorithm idea only; R1 is independent standard
  recursive XY-Cut, R2 is an independent horizontal-first variant).
- LayoutReader: <https://github.com/microsoft/unilm/tree/master/layoutreader> (MIT; background only).
- OmniDocBench: <https://github.com/opendatalab/OmniDocBench> (Apache-2.0; local GT read privately).
- Chunkr Reading Order Bench OSS: <https://huggingface.co/datasets/ChunkrAI/chunkr-reading-order-bench-oss>
  (metadata licence MIT; label download unavailable in this run).
- Community examples consulted for process, not copied: Weng's learning-beyond-gradients repository
  and PR #28 community contribution, `simonsysun/rallytrace`, `Gelmezon/hl-driving`. No source code
  or data was copied from repositories without a clear licence.

This is a research report, not an ACCEPT decision. The scientific status is held in `RESEARCH_HOLD`.
