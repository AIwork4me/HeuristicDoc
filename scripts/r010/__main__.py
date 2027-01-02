"""CLI entry point for the R010 offline simulator and heuristic-learning study.

No subcommand loads a model, calls an OCR/VLM, trains, or invokes an official
scorer.  Model-call counters are reported in the stage evidence.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import pipeline


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, sort_keys=True)[:4000])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("preflight")
    sub.add_parser("profile-real")

    gen = sub.add_parser("generate")
    gen.add_argument("--dataset", choices=("challenge", "natural"), required=True)
    gen.add_argument("--split", choices=("dev", "holdout", "natural_dev", "natural_holdout"),
                     required=True)
    gen.add_argument("--variant", choices=("baseline", "validated"), default="validated")
    gen.add_argument("--version", choices=("G0", "G1", "G2"), default="G0")
    gen.add_argument("--attempts", type=int)

    val = sub.add_parser("validate")
    val.add_argument("--dataset", choices=("challenge", "natural"), required=True)
    val.add_argument("--split", choices=("dev", "holdout", "natural_dev", "natural_holdout"),
                     required=True)
    val.add_argument("--variant", choices=("baseline", "validated"), default="validated")
    val.add_argument("--version", choices=("G0", "G1", "G2"), default="G0")

    # Later-stage commands are dispatched to scripts.r010.stages when available.
    for name in ("oracle", "align", "policy", "replay", "freeze", "evaluate", "report"):
        p = sub.add_parser(name)
        p.add_argument("--version", default=None)
        p.add_argument("--split", default=None)
        p.add_argument("--write", action="store_true")
        p.add_argument("--repeat", type=int, default=1)
        p.add_argument("--warmup", type=int, default=0)
    revise = sub.add_parser("revise01")
    revise.add_argument("--write", action="store_true")
    revise.add_argument("--scratch-root", type=Path)
    revise.add_argument("--tests-receipt", type=Path)
    revise.add_argument("--report-commit")
    args = parser.parse_args(argv)
    try:
        if args.command == "preflight":
            result = pipeline.preflight(args.state_dir)
        elif args.command == "profile-real":
            result = pipeline.profile_real_stage(state_dir=args.state_dir)
        elif args.command == "generate":
            if args.dataset == "challenge":
                if args.split not in ("dev", "holdout"):
                    raise ValueError("challenge split must be dev or holdout")
                result = pipeline.generate_challenge_stage(
                    split=args.split, variant=args.variant, state_dir=args.state_dir)
            else:
                result = pipeline.generate_natural_stage(
                    split=args.split, version=args.version, state_dir=args.state_dir,
                    attempts=args.attempts)
        elif args.command == "validate":
            if args.dataset == "challenge":
                result = pipeline.validate_stage(
                    split=args.split, variant=args.variant, state_dir=args.state_dir)
            else:
                result = pipeline.run_screen_validate_natural(
                    split=args.split, version=args.version, state_dir=args.state_dir)
        elif args.command == "revise01":
            from . import revise01
            argv_revise = []
            if args.state_dir:
                argv_revise += ["--state-dir", str(args.state_dir)]
            if args.scratch_root:
                argv_revise += ["--scratch-root", str(args.scratch_root)]
            if args.tests_receipt:
                argv_revise += ["--tests-receipt", str(args.tests_receipt)]
            if args.report_commit:
                argv_revise += ["--report-commit", args.report_commit]
            if args.write:
                argv_revise.append("--write")
            return revise01.main(argv_revise)
        else:
            from . import stages
            result = stages.dispatch(args)
        _print({"command": args.command, "result": result})
        return 0
    except Exception as exc:
        print("R010_STOP", type(exc).__name__, str(exc)[:800], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
