# HeuristicDoc

**Can a set of small document specialists and testable rules reach PaddleOCR-VL-1.8 quality?** This repository makes the question measurable. Its runtime accepts page images. A coding agent works offline, replays errors, and proposes changes for review.

**[Current Windows task](task/CURRENT)** · [Task index](task/README.md) · [R002 instructions](task/R002.md) · [R006 task](task/R006.md) · [MIT license](LICENSE)

On Windows, point Codex at this repository and say “Execute the task named by task/CURRENT and return the draft PR URL and measured commit.” The runner submits code and redacted evidence for review. A new task follows the review.

**Status** — Early research prototype. R002 recorded Windows RX 7900 XTX PaddleOCR-VL-1.8 inference with five failed pages and no official quality score. R006 is now executing the OmniDocBench-ROCm official scoring chain, five-page repair acceptance, and one frozen full 1,651-page baseline. No claim of parity.

[中文研究方案](docs/PLAN.md) · [方法与源码核对](docs/PRIOR_ART.md) · [Windows Codex 首轮任务](prompts/WINDOWS.md) · [审阅记录](reports/REVIEW.md) · [评测协议](docs/OMNI_EVAL.md)

## Start with the actual model

R002 reuses [PaddleOCR-VL-ROCm](https://github.com/AIwork4me/PaddleOCR-VL-ROCm) for its Windows HIP runtime and diagnostics. Run PP-DocLayoutV4 on CPU and the official PaddleOCR-VL-1.8 BF16 GGUF pair on RX 7900 XTX first. Compare full-page quality, time and adapter memory at every substitution. [Reproduction guide](docs/R002_REUSE.md) · [Experiment design](docs/R002_PLAN.md) · [Memory accounting](docs/R002_MEMORY.md)

## Earlier CPU experiments

Use Python 3.11 or 3.12, Git and Tesseract 5 with English language data. Set `HEURISTICDOC_TESSERACT` to its executable if needed. Set `HD_FONT` to a local TrueType font for synthetic pages (typically Arial on Windows, Liberation Sans on Linux). From the repository root:

```sh
python -m pip install -e .
python -B -m unittest discover -s tests -v
python -m heuristicdoc.dev --out runs/demo
python -m heuristicdoc.dev --out runs/stress --challenge
python -m heuristicdoc runs/demo/images --out runs/parse --policy both
```

Pass a single PNG or a flat directory of images instead of `runs/demo/images` to parse your own material. Use a fresh output path per run. Markdown goes to `md/`. Per-page OCR boxes, confidence, and triggered rules go to `trace/`. This baseline handles horizontal English text and simple aligned numeric tables. It has no math recognizer, learned layout model, general table solver or cross-page logic yet. No original PDF text is read. Do not upload private traces.

## The first change we rejected

A geometry rule fixed all four staggered-column failures in a 20-page synthetic development set. On eight deliberately difficult follow-up pages it improved three, broke four and left one unchanged. Two-column prose and alternating dialogue can have the same geometry. The new rule stays behind `--policy stagger`. See [the complete review and scores](reports/REVIEW.md). These are synthetic Markdown edit distances. They cannot be converted to OmniDocBench scores.

## Experiment contract

| Component | Responsibility |
| --- | --- |
| CPU policy | Group boxes, propose alternative reading orders, reconstruct structured output, expose evidence |
| Small specialist | Supply recognition or local decisions. [First planned text specialist](docs/REC_DML.md) is PP-OCRv5 mobile text recognition on CPU and DirectML |
| Offline Codex | Identify a recurring failure and counterexample, change one mechanism, rerun a paired trial, submit a review package |
| Reviewer | Recompute differences, inspect regressions, accept, revise or reject the change and specify the next test |

The first official target is **97.44** on all 1,651 pages of OmniDocBench v1.6_full, measured against the [PaddleOCR-VL-1.8 technical report](https://arxiv.org/html/2612.04209v1). The [benchmark repository](https://github.com/opendatalab/OmniDocBench) also lists an independent 97.43 result. Compare each reference separately. See [the full plan](docs/PLAN.md) for metrics, scope and falsification criteria.

## Contributions and rights

See [AGENTS.md](AGENTS.md) and [the review protocol](prompts/REVIEW.md). Submit a focused branch and draft pull request. Use only aggregate or original synthetic evidence in public reports. This code is distributed under [MIT](LICENSE). The license does not extend to external data, models or dependencies. No weights or benchmark pages are included. The OmniDocBench dataset specifies non-commercial research use. This independent project is unaffiliated with PaddlePaddle, AMD and Apache OpenDAL.
