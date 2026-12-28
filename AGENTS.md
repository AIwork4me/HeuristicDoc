# HeuristicDoc working agreement

- Run from the repository root. Start with README.md, docs/PLAN.md, reports/REVIEW.md and the specific task in prompts/WINDOWS.md.
- Work on a new branch for each reviewed change. Record the base and measured commit. The measurement command needs a clean tree. Commit code before collecting data, then commit approved summaries separately.
- Offline development feedback is allowed. Never use official test samples, paths, file IDs, hashes, GT, score logs or teacher transcripts to route predictions. No cloud fallback, no full 0.9B model in the candidate. Keep experiments with a shared layout model explicit.
- Keep synthetic trials, cropped recognition, full page evaluation and teacher runs separate. Missing measurements are unknown. Count skipped, malformed or failed outputs. Do not change tests or scoring to hide failure.
- Keep data, model weights, prompts with private content, machine identifiers, tokens, full logs and raw trace files off GitHub. Avoid git add . or git add -A. Run tests and inspect staged changes and the review package before publishing.
- Windows runner proposes improvements. Reviewer checks data isolation, matched inputs, per-slice regressions, speed/quality tradeoffs and reproducibility, then accepts, revises or rejects. A draft PR alone does not authorize a merge or a performance claim.
- Only the designated AIwork4me/HeuristicDoc target is authorized for publishing this project. Preserve existing repositories and branches. Never force push, change a repository's visibility, or request credentials in chat.
