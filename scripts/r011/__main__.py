"""R011 CPU reading-order CLI. No subcommand loads a model or calls a scorer."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def _common_state(parser):
    parser.add_argument("--state-dir", type=Path)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    _common_state(parser)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("preflight"); _common_state(p)
    p.add_argument("--task", default="r011")
    p.add_argument("--require-clean", action="store_true")

    p = sub.add_parser("index"); _common_state(p)
    p.add_argument("--real", dest="what", action="append_const", const="real")
    p.add_argument("--v4", dest="what", action="append_const", const="v4")
    p.set_defaults(what=None)

    p = sub.add_parser("trace-layout"); _common_state(p)
    p.add_argument("--paddlex-root", type=Path)

    p = sub.add_parser("benchmark"); _common_state(p)
    p.add_argument("--dataset", choices=("synthetic", "real"), required=True)
    p.add_argument("--split")
    p.add_argument("--worlds", default="W0,W1,W2")
    p.add_argument("--policies", default="r0,r1,r2_variant,initial")
    p.add_argument("--limit", type=int)
    p.add_argument("--role", default="real_adapt")
    p.add_argument("--layer", default="L1,L2")
    p.add_argument("--tag", default=None)
    p.add_argument("--seed", type=int, default=20270116)

    p = sub.add_parser("simulate"); _common_state(p)
    p.add_argument("--split", default="all")
    p.add_argument("--attempts", type=int)
    p.add_argument("--w2-count", type=int, default=0)
    p.add_argument("--seed", type=int, default=20270112)
    p.add_argument("--force", action="store_true")

    p = sub.add_parser("loop"); _common_state(p)
    p.add_argument("action", choices=(
        "init", "next", "evaluate", "compare", "resume", "status", "select", "adapt-real",
    ))
    p.add_argument("--route")
    p.add_argument("--policy")
    p.add_argument("--world", default="W0,W1")
    p.add_argument("--limit", type=int, default=1000)
    p.add_argument("--tag", default=None)
    p.add_argument("--trial-id")
    p.add_argument("--parent-trial")
    p.add_argument("--pages", type=int, default=1000)
    p.add_argument("--probe")

    p = sub.add_parser("freeze"); _common_state(p)
    p.add_argument("--kind", choices=("vsim", "audit", "all"), default="audit")
    p.add_argument("--write", action="store_true")

    p = sub.add_parser("audit"); _common_state(p)
    p.add_argument("--once", action="store_true")
    p.add_argument("--resume", action="store_true")

    p = sub.add_parser("transfer"); _common_state(p)
    p = sub.add_parser("replay"); _common_state(p)

    p = sub.add_parser("report"); _common_state(p)
    p.add_argument("--stage", default="final")
    p.add_argument("--write", action="store_true")

    p = sub.add_parser("verify"); _common_state(p)
    p.add_argument("--remote", action="store_true")

    p = sub.add_parser("demo"); _common_state(p)
    p.add_argument("--output", type=Path)
    p = sub.add_parser("reproduce"); _common_state(p)
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--output", type=Path)
    p = sub.add_parser("visualize"); _common_state(p)
    p.add_argument("--output", type=Path)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "preflight":
            from .preflight import run
        elif args.command == "index":
            from . import index
            if not args.what:
                args.what = ["real", "v4"]
            # index.run accepts one token; call in deterministic order.
            for what in args.what:
                args.what_single = what
                class A:
                    pass
                item = A(); item.state_dir = args.state_dir; item.what = what
                index.run(item)
            return 0
        elif args.command == "trace-layout":
            from . import trace_layout
            return trace_layout.run(args)
        elif args.command == "benchmark":
            from . import benchmark
            return benchmark.run(args)
        elif args.command == "simulate":
            from . import simulate
            state = Path(args.state_dir) if args.state_dir else None
            if args.split == "all":
                result = simulate.run_all(state=state, force=args.force)
            else:
                result = simulate.generate_split(
                    args.split, args.attempts or simulate.SPLIT_PLAN[args.split][0],
                    state=state, seed=args.seed, w2_count=args.w2_count, force=args.force)
            print(json.dumps({"command": "simulate", "result": result},
                             ensure_ascii=False, sort_keys=True)[:4000])
            return 0
        elif args.command == "loop":
            from . import loop as loop_module
            return loop_module.run(args)
        elif args.command == "freeze":
            from . import freeze
            return freeze.run(args)
        elif args.command == "audit":
            from . import audit
            return audit.run(args)
        elif args.command == "transfer":
            from . import transfer
            return transfer.run(args)
        elif args.command == "replay":
            from . import replay
            return replay.run(args)
        elif args.command == "report":
            from . import report
            return report.run(args)
        elif args.command == "verify":
            from . import verify
            return verify.run(args)
        elif args.command == "demo":
            from . import demo
            return demo.run(args)
        elif args.command == "reproduce":
            from . import reproduce
            return reproduce.run(args)
        elif args.command == "visualize":
            from . import visualize
            return visualize.run(args)
        else:
            raise ValueError("command not implemented yet: " + args.command)
    except Exception as exc:
        print("R011_STOP", type(exc).__name__, str(exc)[:1000], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
