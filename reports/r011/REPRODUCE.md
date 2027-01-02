# Reproducing R011

This package is CPU-only. Public commands use synthetic documents, committed code and stored
aggregate evidence. Full real-data replay requires the local OmniDocBench annotations/images and
the R006 full-02 capture outside this repository; no real image, GT text, private path, model
weight, font file or raw trace is published.

## Environment and dependencies

The recorded environment is Python 3.12.10 on Windows (the final report records the exact
platform string), with NumPy, SciPy, Pillow, psutil, matplotlib, lxml and fontTools available.
The simulation, matching, metrics, failure mining, learning loop, freeze and audit code uses only
these CPU libraries; it does not import or load PaddleX, PaddleOCR, a VLM, a detector, a GPU/NPU
backend, a cloud SDK or an official scorer. Tests may import only the standard library and the
listed CPU libraries.

Optional local data for full private replay:

| variable | meaning | default discovery |
|---|---|---|
| `R011_STATE` | private state root for ledgers, generated manifests and frozen rows | user-local HeuristicDoc/r011-state |
| `R011_FREEZE_DIR` | read-only freeze/audit receipts | user-local HeuristicDoc/r011-freeze |
| `R011_OMNI_GT` | local OmniDocBench annotation JSON | repository data/omni16/OmniDocBench.json |
| `R011_OMNIDOCBENCH_IMAGES` | local page images | sibling images directory |
| `R011_R006_FULL02` | frozen R006 full-02 result directory | user-local R006 judge capture |

Variables are path discovery only; do not put private values into public reports or PR bodies.

## Public CPU commands (no real data needed)

```powershell
python -B -X utf8 -m scripts.r011 demo
python -B -X utf8 -m scripts.r011 reproduce --synthetic --output reports/r011/repro_synthetic.json
python -B -X utf8 -m scripts.r011 visualize
python -B -X utf8 -m unittest discover -s tests -p "test_r011_*.py"
```

Expected behavior:

- `demo` generates one deterministic simulated page, evaluates the frozen route-D policy and
  baselines, states the recorded policy order/EM/Order Edit and writes optional JSON. It does
  not request the network or real data.
- `reproduce --synthetic` creates a fixed-seed subset (5 Dev, 2 Regression, 2 Holdout, 3 Stress,
  4 Ambiguity records = 16 generation attempts), hashes every record, compares the hashes with
  sealed manifests when available, then evaluates seven CPU policies on the five dev pages in W0
  and W1 (70 policy-page evaluations). In this execution all 16 sealed hashes matched and the
  output is stored in `reports/r011/repro_synthetic.json`.
- `visualize` writes `reports/r011/assets/` and copies it to `docs/reading-order/assets/`:
  `comparison.png`/`comparison.svg`, `learning_curve.png`, `sample_efficiency.png`,
  `complexity_quality.png`, `quality_vs_size.png`, `failure_distribution.png`,
  `interactive.html` (offline interactive + 35-second autoplay animation), `demo.json` and
  `manifest.json` with SHA-256 hashes. No video encoder is required; an offline HTML animation is
  used instead of an external video.
- `unittest discover -s tests -p "test_r011_*.py"` currently runs 48 R011 tests. Each test is
  deterministic CPU work; no test makes a model call.

## Full synthetic replay

The official synthetic plan consumed 19,020 of 30,000 allowed generation attempts:

```powershell
python -B -X utf8 -m scripts.r011 preflight --task r011 --require-clean
python -B -X utf8 -m scripts.r011 simulate --split all
```

The state root stores compressed manifests, summaries and failure receipts outside the repository.
The regeneration budget is atomic and non-refundable. Do not remove or rewrite state to obtain a
more favorable history.

Evaluation on a development split is:

```powershell
python -B -X utf8 -m scripts.r011 benchmark --dataset synthetic --split synthetic_dev --worlds W0,W1,W2 --policies r0,r1,r2_variant,candidate_a,candidate_b,candidate_c,candidate_d --limit 1000 --tag local_dev_check
```

The learning loop contract is:

```powershell
python -B -X utf8 -m scripts.r011 loop init
python -B -X utf8 -m scripts.r011 loop next --route A
# Agent reads failure evidence, fills pending trial fields, edits a policy and commits.
python -B -X utf8 -m scripts.r011 loop evaluate --trial C-A-001
python -B -X utf8 -m scripts.r011 loop compare --trial C-A-001
python -B -X utf8 -m scripts.r011 loop status
python -B -X utf8 -m scripts.r011 loop resume
python -B -X utf8 -m scripts.r011 loop select
```

`loop next` never writes the hypothesis. `loop evaluate` requires a clean committed tree and
reserves budget; `loop compare` requires the same page set and appends a trial even on rejection.
A residual probe is opened with a fixed definition under the loop probe registry; it is still
budgeted and logged as a trial.

## Real-data sequence

Only run these after the local R006/R011 state and OmniDocBench sources are present:

```powershell
python -B -X utf8 -m scripts.r011 index --real
python -B -X utf8 -m scripts.r011 index --v4
python -B -X utf8 -m scripts.r011 trace-layout
python -B -X utf8 -m scripts.r011 freeze --kind vsim --write
python -B -X utf8 -m scripts.r011 transfer
python -B -X utf8 -m scripts.r011 loop adapt-real
python -B -X utf8 -m scripts.r011 freeze --kind audit --write
python -B -X utf8 -m scripts.r011 audit --once
python -B -X utf8 -m scripts.r011 replay
python -B -X utf8 -m scripts.r011 report --stage final --write
python -B -X utf8 -m scripts.r011 verify --remote
```

The order is not optional. The Vsim receipt must precede Real-Z transfer; the unified
`audit_freeze.json` must precede `audit --once`; Real-Audit/Synthetic-Holdout quality cannot be
read before the reveal. Receipts are created with exclusive-create and read-only mode. The audit
reveal is one-time; a second call must fail. Real-Z first transfer is also one-time and records
`feedback_visibility=EXPOSED`.

## What is expected

The final report has exactly seven sections:

1. 版本与范围
2. 上轮意见处理
3. 配对结果
4. 本轮验收
5. 复现与原始证据摘录
6. 失败与反例
7. 结论与下一步

The final `results.json` is generated from the same state as `REVIEW.md`; `verify` regenerates the
body and checks the SHA-256, recomputes the seven sections, checks every asset manifest hash,
checks freeze-receipt read-only flags and freeze-before-reveal order, checks zero new model/OCR/
official calls, scans public text for private path/credential markers, and (with `--remote`)
compares the GitHub Draft PR body/head/base/state.

Recorded final checkpoints:

- Vsim commit `e705b0c71f69737f331dc29d4a8366c02c7c88b4`, policy SHA-256
  `6df5703c9c4472e11bc8a0e48433a257af8ba1f087a9a24f932524d950de575b`.
- V* commit `113429b23ace307a0ee2a8c37738c5af87b82787` (one accepted Real-Adapt update).
- Vsim freeze receipt SHA-256 `503427598da41942543b5b01f9e69f1066ae81b2a399b95c8babc4c6a5b53f1c`.
- Audit freeze receipt SHA-256 `c459cf1fb81055dffaa66f904f2066535f1fa192ad19fdf305f282c482ede076`.
- Audit reveal SHA-256 `297af6e6a7b766d7b543dcd0dcbadb1fbe9ccf54d57008e7156de9bfd8269800`.

The recorded synthetic results are in `LEARNING_HISTORY.md`; the actual-read audit result is
negative for real replacement (BEAT_XYCUT/MATCH_V4/BEAT_V4 all FAIL). `RESEARCH_HOLD` is the
expected scientific state, not a failed build.

## Recorded champion vs from-scratch Coding Agent run

Replaying the committed champion (`candidate_d`, Vsim/V*) reproduces its exact deterministic
outputs and the report's aggregate tables. Re-running the *discovery process* from scratch is a
different experiment: a Coding Agent must inspect failures, write hypotheses, edit code, and run
the same protected ledger/evaluation loop; a different model or session may find a different
program and is not guaranteed to reproduce the same search trajectory. The append-only ledger and
all rejected versions are evidence of the observed process, not a guarantee that every future
agent follows the same path.

No model, OCR, VLM, training, GPU/NPU, cloud call or official scorer is authorized by these
commands. No network is required for the public demo/reproduce/visualize path.
