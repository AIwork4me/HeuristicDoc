# Community Effort Drafts (not posted)

**Status:** local drafts only. Nothing here was sent to X, LinkedIn, a mailing list, or an external
repository. Use only after the project owner's review.

## One-sentence problem

Can a Coding Agent replace a document layout model's reading-order head with transparent CPU
heuristics while observing no OCR text, no neural features and no original GT order?

## Method in brief

R011 builds a minimal logical-tree document simulator, runs a real failure → hypothesis →
policy-code-edit → same-batch paired-evaluation loop, keeps every rejected version in an
append-only ledger, freezes the synthetic champion before a one-time Real-Z transfer, makes at
most five Real-Adapt updates, and then audits on frozen Synthetic-Holdout and Real-Audit roles.
It never calls a model, trains weights, or hides held-out failures.

## Independent contribution

- A minimal, template-disjoint document simulator plus public non-neural worlds W0/W1/W2 and a
  locked ambiguity set.
- A CPU-only, reproducible heuristic-learning loop with 10 real trials, a rejected/rolled-back
  trial, a policy simplification, and a residual-probe trial.
- A transparent final parser (4,216 bytes at Vsim; slightly larger V*) that learns from failures
  rather than being pre-written with post-hoc rationales.
- An honest negative real audit: strong synthetic results do **not** establish replacement.

## Measured numbers

- Synthetic-Dev 10,000-page selection (W0/W1 family-equal Order Edit): route D champion
  **0.052581 / EM 0.9091**; route B 0.052616 / 0.9087; route A 0.052973 / 0.9035; route C
  0.064452 / 0.8300.
- Synthetic-Holdout 5,000 pages (template families unseen): Vsim/V* **EM 0.8554, OE 0.1050** in
  W0 and W1; R1 0.6796 / 0.1242; R2 variant 0.3454 / 0.1876; R0 0.0 / 0.6159.
- Zero-shot Real-Z: L1 Vsim **EM 0.5500 / OE 0.2171** vs R1 0.7042 / 0.0983; L2 Vsim
  0.0728 / 0.1591 vs R1 0.0777 / 0.0613 and T(V4) 0.0874 / 0.0167.
- Real-Adapt feedback: **1 of 5 allowed policy updates** accepted; L1 OE 0.1863→0.1617 and L2 OE
  0.1374→0.1271, with synthetic-regression predictions unchanged.
- Real-Audit L2 W1: V* vs R1 delta **+0.1069**, 95% CI [+0.0723, +0.1449]; V* vs T(V4) delta
  **+0.1533**, 95% CI [+0.1122, +0.1969]; `BEAT_XYCUT = FAIL`, `MATCH_V4 = FAIL`,
  `BEAT_V4 = FAIL`; only 17 full comparable pages and an 11.76 pp EM drop against T.

## Most important failure

The final parser is deterministic and valid on every evaluated page, but its band-column
regularity does not generalize to real annotation geometry. On Real-Audit it is worse than both
simple XY-Cut and the frozen V4 teacher order. L3 request-equivalence was not provable without
loading models, so official Reading Order scoring is `NOT_RUN`; Chunkr labels stayed
`UNAVAILABLE`. The project therefore ends in **RESEARCH_HOLD**, not a replacement claim.

## Zero-shot Sim2Real and real feedback

Zero-shot transfer was weak in both L1 and L2. Real feedback helped modestly but remained far
below R1/V4. There is no zero-gap claim, no “built the best” claim and no claim that a community
case establishes this result.

## Scope

Reading order only, on a fixed candidate set; no detection, OCR, table structure, formula
recognition, text preservation or official-score improvement is claimed. OmniDocBench pages are
historically accessed; Real-Z/Audit are newly locked internal roles, not an unseen external
benchmark. Only one Coding Agent session drove the four routes (`SHARED_CONTEXT`).

## Links and reproduction

- Repository: <https://github.com/AIwork4me/HeuristicDoc>
- R011 Draft PR: <https://github.com/AIwork4me/HeuristicDoc/pull/19>
- Public explainer and assets: [README.md](README.md), [POLICY_EXPLAINER.md](POLICY_EXPLAINER.md),
  [REPRODUCE.md](REPRODUCE.md), [interactive demo](assets/interactive.html).

```powershell
python -B -X utf8 -m scripts.r011 demo
python -B -X utf8 -m scripts.r011 reproduce --synthetic --output reports/r011/repro_synthetic.json
python -B -X utf8 -m scripts.r011 visualize
python -B -X utf8 -m unittest discover -s tests -p "test_r011_*.py"
```

## Difference from existing work

Unlike a neural reading-order head, this policy is inspectable, deterministic CPU code with no
weights. Unlike a hand-written XY-Cut implementation, the policy was edited by an outer Coding
Agent in response to paired failure evidence, including an explicit rejected trial. Unlike many
benchmark announcements, this report preserves negative zero-shot, Real-Audit and L3 results.

## X draft (≤280 English characters, not posted)

```text
Can a coding agent learn document reading order without OCR or neural nets? We ran a CPU-only loop: strong on synthetic, but still worse than XY-Cut/V4 on real pages. Engineering complete; research HOLD. https://github.com/AIwork4me/HeuristicDoc/pull/19
```

## LinkedIn draft (not posted)

We just completed a deliberately narrow experiment: can a Coding Agent improve a document
reading-order policy through real failure feedback, without OCR text, neural networks, GPUs or
model calls?

The engineering loop worked. Ten append-only trials produced a 4,216-byte CPU parser that reached
EM 0.9091 on a 10,000-page synthetic development set and EM 0.8554 on unseen synthetic template
families. One rejected trial was rolled back; one policy simplification preserved every
prediction; one locked residual probe fixed four hidden non-RTL failures.

The honest audit is more important than the synthetic win. On the frozen Real-Audit role, the
final V* was worse than both simple XY-Cut and PP-DocLayoutV4's original order. Real-Z zero-shot
transfer was weak, and one real-feedback update helped only modestly. Official L3 replay could not
prove request/crop identity without loading models, so it remains NOT_RUN.

Status: engineering complete, research HOLD. We are sharing the code, synthetic simulator,
ledger, figures and negative results so others can improve the method without repeating our
mistakes. Draft PR: https://github.com/AIwork4me/HeuristicDoc/pull/19

No “first”, no “solved reading order”, no “replaces OCR/VLM” claims.
