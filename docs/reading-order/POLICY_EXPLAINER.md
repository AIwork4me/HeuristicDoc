# R011 Policy Explainer

This file explains what the deployed policies actually do, what each world observes, and which
claims the experiments support. The selected synthetic champion is route D (`candidate_d`);
its frozen version is **Vsim** and the Real-Adapt update is **V***. Both are deterministic CPU
code with no learned weights, no lookup table, no OCR and no model dependency.

## Inputs and invariants

Policies receive only a validated `PageObservation` with page width/height, shuffled anonymous
region IDs, and the fields allowed for the declared world:

- W0: anonymous bounding boxes (`x0,y0,x1,y1`) and optional quad points.
- W1: W0 plus coarse type from the fixed ten-value vocabulary.
- W2: W1 plus nine image-statistic floats from a non-neural renderer or cropped image.

The policy never receives GT order, source names, paths, text, original IDs, historical outputs,
column truth, or the judge's ID mapping. The exact same policy code can be run on any world;
route D ignores both types and visual cues, so its W0 and W1 outputs are identical. Route C
intentionally uses W1 types and falls back to R1-like XY-Cut when W0 has no type field.

## Final Vsim / V*: route D band-column grammar

`heuristicdoc/reading_order/policies/candidate_d.py` implements seven transparent steps:

1. **Bottom micro-furniture detection.** A region is a footer-like sink only if it starts in the
   bottom 10% of the page, is narrower than 20% of page width, shorter than 5% of page height,
   and has area below 0.3% of page area. The narrow-shape guard (added by the C-D-003 residual
   probe) prevents small bottom captions from being mistaken for footers.
2. **Spanning separator detection.** A region is a horizontal band separator if its width is at
   least 60% of page width and it touches both page sides (left edge ≤15% width, right edge ≥85%
   width). This avoids treating a sidebar main column as a page-spanning element (the mistake
   that caused C-A-003's rollback).
3. **Top front matter.** Regions whose vertical center lies above the first separator's top edge
   are ordered as a row-aware block. This correctly orders header/page-number clusters even when
   their top edges differ by a few pixels.
4. **Bands between separators.** Remaining regions are assigned to bands by vertical center;
   separators themselves are emitted in top-down order. This recovers cross-band titles and
   multi-band layouts.
5. **Columns inside a band.** The policy merges the x-intervals of band regions and cuts at
   vertical projection gaps wider than `max(0.5, 0.004 × page_width)`. Columns are read
   left-to-right. This is the step that fixed row-major column interleaving.
6. **Row clustering inside columns and gutter-free bands.** Within a column (or when a band has
   no vertical gutter), vertically overlapping boxes that are horizontally disjoint (overlap
   ≤10% of the narrower width) form a row and are read left-to-right. Boxes with overlapping x
   stay in vertical order. This is the only behavioral change from Vsim to V*; it was triggered by
   Real-Adapt same-row y-jitter. Synthetic-Regression predictions are identical.
7. **Bottom sinks.** Bottom micro-furniture is emitted last, row-aware.

The route-D policy source is 4,216 bytes / 92 non-empty non-comment lines at Vsim (V* adds the
row-clustering helper and is slightly larger). All ordering is decided by geometry and stable
geometric tuple tie-breaks; anonymous IDs never influence comparison order. Identical geometry
with different IDs is an ambiguity, not an error counted against the policy.

## Route A: recursive projection-gap decomposition

Route A started as row-major (EM 0.091, OE 0.4873 on the 1,000-page fast set). Its accepted
revisions added:

- recursive cuts at the largest page-normalized x/y projection gap (independent of the R1
  baseline implementation);
- a top micro-region bubble for tiny top-band boxes;
- a both-edge-spanning separator gate before recursion;
- the top-micro and separator helpers retained in the final 4,856-byte policy.

Route A is a useful ablation: a recursive geometry route alone reaches EM 0.9035/OE 0.05297 on
full Synthetic-Dev, but still interleaves 6 pages per world that Vsim's band-column grammar
orders exactly. The rejected C-A-003 trial is its most important negative evidence.

## Route B: global precedence DAG

`candidate_b.py` builds a directed edge from region A to region B when A's top edge is smaller and
their x-intervals overlap by more than 50% of the narrower width. It emits the DAG with a Kahn
topological order: front matter is selected by top edge until the first full-width separator;
after that, the policy continues down the current column when a successor is ready, otherwise
picks the leftmost ready column. Bottom micro-regions are final sinks. A defensive cycle remainder
is retained in the trace schema, but the geometric edge relation strictly increases top edge, so
no cycle occurred in the measured sets.

This single structural revision replaced a greedy local successor walk (EM 0, OE 0.6043) and
reached EM 0.91, OE 0.05184 on the fast set. It ties Vsim on synthetic holdout almost exactly;
route D wins the pre-registered tie-break on CPU P95 and source bytes. Route B remains the
strongest independent geometric controller and is included in the frozen audit.

## Route C: coarse-type layout hierarchy

`candidate_c.py` treats W1/W2 coarse types as layout evidence:

- header and top-half page_number regions form front matter;
- footer and bottom-half page_number regions form back matter;
- wide `title`-typed regions split the body into horizontal bands;
- XY-Cut orders the regions inside each band.

Its W1/W2 fast-set EM rose from 0.75 to 0.91 and OE to 0.05184, matching Vsim on W1. Its W0
fallback (no type field) stays at EM 0.7508 / full-dev OE 0.0763, so the equally weighted W0/W1
selection metric ranks C below D/B/A. Route C explains the type ablation: coarse labels are
helpful to a type-aware route but are not required for the geometry-only champion. The policy
imports the independent `baselines._xycut` helper; its recorded source bytes include that
explicit dependency (7,327 bytes total).

## Baselines

| name | rule | role |
|---|---|---|
| R0 / minimal | sort by `(y0, x0)` | minimal top-left baseline |
| R1 | independent recursive standard XY-Cut | strongest simple geometric baseline |
| R2 variant | independent horizontal-first hierarchical whitespace parser | algorithm-family comparator; **not** a claimed implementation of XY-Cut++ |
| T | original PP-DocLayoutV4 order from R006 full-02 | teacher-order reference for L2; not deployable |

No baseline reads anonymous IDs, input array order, GT or original model order.

## World ablation and actual value of information

Synthetic route results are deliberately compared with the same policy code on the same candidate
set:

- **Vsim/V*** ignore types and visual cues: W0 and W1 metrics are identical (EM 0.8554, OE 0.1050
  on Synthetic-Holdout; on full dev selection EM 0.9091, OE 0.052581 in both).
- **W2** was evaluated on the controlled 100-page holdout subset: Vsim/V* EM 0.86, OE 0.1036,
  essentially identical to W0/W1. The non-neural image statistics did not improve this
  geometry-only parser on the synthetic proxy renderer. W2 is a controlled ablation, not a
  claim about all possible visual features.
- **Route C** demonstrates that coarse types can help a type-aware hierarchy on W1 (EM 0.9091)
  while its W0 fallback is much weaker (EM 0.7508). The type field is therefore useful but not
  necessary for the selected policy.
- The 10 ambiguity pairs have identical candidate geometry/types/visual statistics in W0/W1/W2
  and different legal GT orders; they are counted as indistinguishable, not as algorithmic
  failure.

## Why the real audit fails

The synthetic grammar is structurally too clean for real annotation geometry. On Real-Audit L2
W1, V* has worse Order Edit than both R1 and T:

- V* vs R1 macro delta +0.1069, source-cluster 95% CI [+0.0723, +0.1449];
- V* vs T(V4) macro delta +0.1533, 95% CI [+0.1122, +0.1969];
- only 17 full one-to-one comparable pages; on those, EM drops 11.76 pp against T.

The failure is not that the parser is random: it is deterministic, valid on every page and
improves substantially over R0. It simply captures a narrow synthetic column/band regularity and
not the broad real-document reading-order semantics (figure/caption grouping, multi-column
stories, irregular text flow, footnotes, reading direction). The Real-Adapt row-clustering revision
improved L1/L2 slightly but did not change that conclusion. That is why the final status is
`RESEARCH_HOLD` despite the engineering success.

## Reproduction

`python -B -X utf8 -m scripts.r011 demo` runs the policy on one synthetic page and prints
per-policy orders and metrics. `reproduce --synthetic` regenerates a deterministic subset and
hashes it; `visualize` rebuilds the figures and interactive HTML from stored prediction rows;
`verify` checks report/asset/freeze consistency. `assets/interactive.html` has no external CSS,
JavaScript, fonts or network calls.
