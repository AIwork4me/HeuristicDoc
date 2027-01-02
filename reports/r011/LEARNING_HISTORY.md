# R011 Learning History

All results below come from the private append-only ledgers (`trials.jsonl`, the Real-Adapt ledger
and the budget ledger) and were regenerated into the public aggregate by `scripts.r011.report`.
Only one Coding Agent session drove the four routes; `SHARED_CONTEXT` applies throughout.

## Synthetic loop summary

The synthetic fast set is the first 1,000 pages of Synthetic-Dev with W0/W1. The primary metric
is the mean across W0/W1 of the per-template-family equal-weight mean Normalized Order Edit
(lower is better). Every promoted trial also had to keep Synthetic-Regression (2,000 pages,
W0/W1) non-regressing. C-D-003 is a locked four-page development probe (W0/W1) used to test a
residual failure discovered only by the complete 10,000-page development selection.

| trial | route / policy | change type | fast primary OE before→after | fast EM before→after | regression OE before→after | fixed/lost | decision |
|---|---|---|---:|---:|---:|---:|---|
| C-A-001 | A / candidate_a | STRUCTURAL_EDIT | 0.487298→0.074626 | 0.091→0.750 | 0.488092→0.076992 | 1,342 / 24 | KEEP |
| C-A-002 | A / candidate_a | STRUCTURAL_EDIT | 0.074626→0.054142 | 0.750→0.890 | 0.076992→0.055207 | 280 / 0 | KEEP |
| C-A-003 | A / candidate_a | STRUCTURAL_EDIT | 0.054142→0.084836 | 0.890→0.813 | not run (fast failed) | 40 / 194 | REJECT / rolled back |
| C-A-004 | A / candidate_a | STRUCTURAL_EDIT | 0.054142→0.052258 | 0.890→0.904 | 0.055207→0.052855 | 40 / 12 | KEEP |
| C-B-001 | B / candidate_b | STRUCTURAL_EDIT | 0.604251→0.051842 | 0.000→0.910 | 0.600157→0.052639 | 1,820 / 0 | KEEP |
| C-C-001 | C / candidate_c | STRUCTURAL_EDIT | 0.074626→0.064384 | 0.750→0.820 | 0.076992→0.066100 | 140 / 0 | KEEP |
| C-C-002 | C / candidate_c | STRUCTURAL_EDIT | 0.064384→0.063234 | 0.820→0.830 | 0.066100→0.064815 | 20 / 0 | KEEP |
| C-D-001 | D / candidate_d | STRUCTURAL_EDIT | 0.746743→0.051842 | 0.000→0.910 | 0.747871→0.052639 | 1,820 / 0 | KEEP |
| C-D-002 | D / candidate_d | POLICY_SIMPLIFICATION | 0.051842→0.051842 | 0.910→0.910 | 0.052639→0.052639 | 0 / 0 | KEEP |
| C-D-003 | D / candidate_d | STRUCTURAL_EDIT (probe 4 pages) | 0.080357→0.000000 | 0.000→1.000 | 0.052639→0.052639 | 8 / 0 | KEEP |

### What each decision meant

- **C-A-001 (column integrity).** Initial row-major failed 909/1,000 pages per world (819
  column-interleaving, 90 vertical-RTL). Recursive page-normalized whitespace cuts removed
  column interleaving; order edit fell from 0.487298 to 0.074626. Twelve pages per world were
  newly lost because cuts could put a small top page number after the title.
- **C-A-002 (small top box).** A geometry-only top micro-region bubble restored page-number
  ordering: +140 exact pages per world, no new losses.
- **C-A-003 (over-broad separator — rejected).** Treating every region wider than 60% of page
  width as a separator fixed 20 L-shape interleavings but lost 97 pages per world, chiefly
  vertical-sidebar main columns. The trial was rejected; the policy file was restored from the
  best commit and the rejected diff, predictions and paired counts remain in the ledger.
- **C-A-004 (both-edge-spanning separator).** Requiring a separator to begin near the left margin
  and end near the right margin fixed 20 pages and lost 6 per world; kept at EM 0.904 and OE
  0.052258.
- **C-B-001 (global precedence graph).** Greedy local successors left page numbers at the end and
  reversed columns. A vertical-precedence DAG with Kahn topological emission, front-matter
  ordering, column continuation and bottom sinks solved 1,820/2,000 paired page-worlds without a
  loss; only 90 RTL pages per world remain.
- **C-C-001 / C-C-002 (coarse types).** The typed route used header/page-number anchors and then
  wide title-type band separators. W1 reached EM 0.9091 and OE 0.051842; W0 stayed on the
  geometry fallback at EM 0.7508 / OE 0.0763, so its combined score is lower. This is evidence
  for the value of type information in this route, not evidence that types are necessary for the
  geometry-only champion.
- **C-D-001 (free band/column grammar).** Spanning separators define bands, projection gaps
  define columns, top front matter is above the first separator, and bottom micro boxes are
  sinks. It matched route B's fast/regression scores with one structural edit.
- **C-D-002 (simplification).** Removed a duplicate geometry-key helper and reused `predict_order`
  in the trace. Every fast and regression prediction stayed identical while policy source
  decreased 4,564→4,092 bytes.
- **C-D-003 (locked residual probe).** Complete-dev selection exposed four non-RTL failures
  hidden by the 1,000-page fast set. A private probe definition pinned those four pages; adding a
  narrow-shape guard to the bottom-furniture predicate fixed all four in W0 and W1 (8/8) and left
  Synthetic-Regression predictions unchanged.

## Vsim selection

Selection used the complete Synthetic-Dev (10,000 pages, W0/W1; 20,000 page-worlds per route)
after the route trials and simplification/residual repair. Pre-registered order: legal complete
permutation/no leakage → lower family-equal Order Edit → higher EM → fewer severe regressions vs
route initial on Synthetic-Regression → lower CPU P95 → smaller source → earlier version.

| route | policy | selected trial | primary OE | EM | CPU P95 ms | source bytes | noncomment lines |
|---|---|---|---:|---:|---:|---:|---:|
| D | candidate_d | C-D-003 | 0.052580975 | 0.9091 | 0.1307 | 4,216 | 92 |
| B | candidate_b | C-B-001 | 0.052616290 | 0.9087 | 0.259 | 4,817 | 105 |
| A | candidate_a | C-A-004 | 0.052973263 | 0.9035 | 0.1965 | 4,856 | 106 |
| C | candidate_c | C-C-002 | 0.064451583 | 0.8300 | 0.1963 | 7,327 | 142 |

Route D was selected. Vsim commit:
`e705b0c71f69737f331dc29d4a8366c02c7c88b4`; policy file SHA-256:
`6df5703c9c4472e11bc8a0e48433a257af8ba1f087a9a24f932524d950de575b`.
The same 909/10,000 pages per world remain unresolved (vertical RTL column reversal); 0 non-RTL
development failures remain after C-D-003. Selection history archived two earlier records
(provisional route-D selection before simplification/repair). Vsim was frozen read-only before
any real page was scored.

## Real-Z zero-shot first transfer

The frozen Vsim was evaluated once on the frozen Real-Z role. `feedback_visibility=EXPOSED`;
the metrics below were not used to choose or modify Vsim.

| layer | pages / sources | Vsim EM | Vsim OE | R1 EM / OE | T(V4) EM / OE |
|---|---:|---:|---:|---:|---:|
| L1 human boxes W0 | 240 / 206 | 0.5500 | 0.2171 | 0.7042 / 0.0983 | — |
| L2 V4 boxes W0 | 206 / 180 | 0.0728 | 0.1591 | 0.0777 / 0.0613 | 0.0874 / 0.0167 |

Paired vs R1: L1 fixed/lost/severe = 10/47/27; L2 = 0/1/0. Paired vs T(V4) on L2 =
0/3/2. Real-Z L2 had 34 unavailable pages. The zero-shot transfer is negative.

## Real-Adapt real feedback

Only Real-Adapt is allowed to trigger a policy update. One revision was attempted and accepted;
the limit is five, and a rejected/rolled-back revision would also count.

### R-001 — row clustering after same-row y-jitter (POLICY_UPDATE, accepted)

- **Trigger:** Real-Adapt L1 had 282/658 non-exact pages (EM 0.5714, OE 0.1863): 157
  OTHER_ORDER_MISMATCH, 62 HEADER_FOOTER_DISPLACED, 56 CAPTION_PARENT_SEPARATED,
  7 PAGE_NUMBER_AFTER_TITLE. Examples: same-row headers with y0 121/125/133 were sorted by y0
  instead of left-to-right; adjacent figures at y0 751/754 were swapped; four small blocks at
  y0 1555–1560 were reversed. L2 baseline: EM 0.0830, OE 0.1374 on 554 pages.
- **Hypothesis:** within front matter, gutter-free bands, columns and bottom furniture, boxes
  that overlap vertically but are horizontally disjoint form a row read left-to-right; boxes with
  overlapping x remain vertical. The overlap tolerance is 10% of the narrower width, fixed before
  evaluation.
- **Synthetic presence / simulator gap:** synthetic top-matter and band pages exposed the basic
  row relation, but synthetic columns are too clean and under-represent real annotation jitter;
  no simulator update was made in this policy-only trial. The gap is recorded in the trial entry.
- **Minimal synthetic counterexample:** three horizontally disjoint boxes at y0 100/104/108 with
  left-to-right GT, plus two same-x overlapping-y boxes with top-to-bottom GT.
- **Measured:** Real-Adapt L1 fixed 32 / lost 3, EM 0.5714→0.6155, OE 0.1863→0.1617; L2 fixed 1
  / lost 0, EM 0.0830→0.0848, OE 0.1374→0.1271; primary mean 0.161821→0.144406. Synthetic-
  Regression primary 0.0526386→0.0526386 with identical predictions. Adopted as **V*** at
  commit `113429b23ace307a0ee2a8c37738c5af87b82787`.
- **Residual:** 250/658 L1 and 507/554 L2 pages remain non-exact; no second simple mechanism was
  established before stopping, so the real-feedback count stays at 1/5. This is not zero Sim2Real
  gap and not evidence of a real-document win.

## Frozen audit and scientific criteria

The unified freeze was written read-only before the audit; the audit was then executed exactly
once. Synthetic-Holdout: 5,000 pages W0/W1 plus 100 controlled W2 pages. Real-Audit L1: 300 pages /
233 sources (W0). Real-Audit L2: 266 pages / 205 sources (W0/W1 ablation; W1 primary), with 34
unavailable pages. 2,000 source-cluster paired bootstrap draws (seed 20270113), all draws valid.

### Criteria

| criterion | result | evidence |
|---|---|---|
| HL_LOOP_OBSERVED | OBSERVED | 9 structural trials (8 accepted, 1 rejected+rolled back), 1 simplification, 1 locked probe; real diffs, same-batch paired evaluation and append-only ledger |
| BEAT_XYCUT | **FAIL** | Real-Audit L2 W1 V* vs R1 delta +0.106928; 95% CI [+0.072251, +0.144919] |
| MATCH_V4 | **FAIL** | Real-Audit L2 W1 V* vs T delta +0.153271; 95% CI [+0.112221, +0.196912]; only 17 full comparable pages; EM drop 11.76 pp (limit ≤1 pp); 266 valid pages / 205 sources |
| BEAT_V4 | **FAIL** | same audit; CI upper > 0 |
| OFFICIAL_ORDER_IMPROVED | INSUFFICIENT_EVIDENCE | no legal request-equivalent full 1,651-page replay; official score NOT_RUN |
| L3 | NOT_RUN / INSUFFICIENT_REPLAY | region identity, crop and OCR request equivalence not proven; no model called |
| CHUNKR | UNAVAILABLE | label-bearing metadata/licence download failed; no score generated |

### Other audit results

- Synthetic-Holdout (5,000 pages, W0/W1): Vsim/V* EM 0.8554, OE 0.1050 in both worlds. Controlled
  W2 100 pages: EM 0.86, OE 0.1036. R1: EM 0.6796, OE 0.1242; R2 variant: EM 0.3454, OE 0.1876;
  R0: EM 0.0, OE 0.6159. Route A: 0.8416/0.1066; route B: 0.8552/0.1051; route C W0/W1:
  0.6796/0.8468 EM.
- Real-Audit L1 (300 pages, W0): Vsim EM 0.5000/OE 0.2421; V* 0.5633/0.2180; R1 0.6733/0.1000;
  route A 0.6300/0.1071; route C 0.6733/0.1000. Real feedback improved Vsim on both layers, but
  it still trails R1 and T.
- Real-Audit L2 W1: Vsim OE 0.1787, V* 0.1720, R1 0.0651, T 0.0188. W0 gave the same policy
  numbers for geometry-only Vsim/V*.
- Budget at report freeze (after demo/reproduce/visualize): 319,114 / 400,000 policy-page
  evaluations; 19,037 / 30,000 synthetic generation attempts. No model/training/GPU/NPU/cloud/
  official-scoring calls.

## Tests and reproduction

The R011-focused test suite contains 48 tests (`test_r011_a` through `test_r011_e`) covering strict
input/output schemas, leakage/permutation/ID invariance, matching, metrics, 12 fault classes,
ambiguity pairs, budget non-refundability, loop failure mining and caching, freeze receipts,
policy loading, audit aggregation, and report/visualization helpers. The full test receipt is in
the final report. Run:

```powershell
python -B -X utf8 -m unittest discover -s tests -p "test_r011_*.py"
```

The fixed-seed synthetic subset in `reports/r011/repro_synthetic.json` is reproducible on CPU:
16 generation attempts and 70 policy-page evaluations; all 16 sealed record hashes matched.
