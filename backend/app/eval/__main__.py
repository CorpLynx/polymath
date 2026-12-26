"""Course quality evaluation. Run it before changing any prompt or model.

    python -m app.eval run                     the five golden briefs with the configured provider
    python -m app.eval run --no-network        FakeProvider and fixed sources, offline (the CI smoke run)
    python -m app.eval run --provider anthropic --rubric --only photography writing-poetry
    python -m app.eval run --rubric all --only intro-chemistry beginner-latin quantum-cryptography \
        writing-poetry                         the cost comparison set, grading every module 1 lesson
    python -m app.eval run --save-stages ...   also save every stage's output, for replay runs
    python -m app.eval run --resume-from eval/results/<date>-<label>-stages --rerun-from write_module ...
                                               start from saved stages and run only lesson writing onward
    python -m app.eval issues eval/results/<file>.json --kind format
                                               list the critic's issues in a results file
    python -m app.eval style --runs 5          the real critic on the style fixtures, five times each
    python -m app.eval accuracy --runs 5       the real fact check on a correct lesson and on the same lesson
                                               with seven planted mistakes, five times each

Results go to backend/eval/results/<date>[-<label>].json (or --out) and are compared with the previous run.
The exit code is 0 only when every course builds and passes every check.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings
from app.eval.accuracy import accuracy_json, accuracy_summary, run_accuracy_eval
from app.eval.golden import by_name
from app.eval.run import (
    RESULTS_DIR,
    EvalSetup,
    Replay,
    ReplayError,
    build,
    compare,
    previous_results,
    stages_file,
    summary,
    to_json,
)
from app.eval.style import FIXTURES, run_style_eval, style_json, style_summary
from app.logs import configure_logging
from app.providers.base import LLMProvider
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry
from app.schemas.jobs import STAGES as STAGE_ORDER
from app.sources import adapters_for
from app.sources.base import SourceAdapter
from app.sources.fixed import FixedSourcesAdapter


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.eval")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="build the golden briefs and check them")
    run.add_argument("--provider", help="provider name (default: the server's default provider)")
    run.add_argument("--no-network", action="store_true", help="FakeProvider and fixed sources, offline")
    run.add_argument(
        "--rubric",
        nargs="?",
        const="sample",
        choices=["sample", "all"],
        help="also grade each sample lesson with a model, or every module 1 lesson with 'all'",
    )
    run.add_argument("--only", nargs="+", metavar="NAME", help="just these golden briefs")
    run.add_argument("--out", type=Path, default=RESULTS_DIR, help="results folder")
    run.add_argument("--label", help="added to the results file name: <date>-<label>.json")
    run.add_argument("--save-packages", action="store_true", help="also save each course package")
    run.add_argument(
        "--save-stages", action="store_true", help="also save every stage's output, for replay runs"
    )
    run.add_argument(
        "--resume-from", type=Path, metavar="FOLDER", help="a <stem>-stages folder saved with --save-stages"
    )
    run.add_argument(
        "--rerun-from",
        choices=[s for s in STAGE_ORDER if s != "brief"],
        help="with --resume-from: the first stage to run again (earlier stages come from the folder)",
    )
    accuracy = sub.add_parser("accuracy", help="run the fact check on the accuracy fixtures (eval/fixtures)")
    accuracy.add_argument("--runs", type=int, default=5, help="fact-check runs per version of the lesson")
    accuracy.add_argument("--provider", help="provider name (default: the server's default provider)")
    accuracy.add_argument("--no-network", action="store_true", help="FakeProvider (checks the harness only)")
    accuracy.add_argument("--fixtures", type=Path, default=FIXTURES, help="folder with the fixture files")
    accuracy.add_argument("--out", type=Path, default=RESULTS_DIR, help="results folder")
    issues = sub.add_parser("issues", help="list the critic's issues in a results file")
    issues.add_argument("results", type=Path, help="a results file from `run`")
    issues.add_argument("--kind", help="only issues of this kind, e.g. format")
    style = sub.add_parser("style", help="run the critic on the style fixtures (eval/fixtures)")
    style.add_argument("--runs", type=int, default=5, help="critic runs per fixture")
    style.add_argument("--provider", help="provider name (default: the server's default provider)")
    style.add_argument("--no-network", action="store_true", help="FakeProvider (checks the harness only)")
    style.add_argument("--fixtures", type=Path, default=FIXTURES, help="folder with the two fixture files")
    style.add_argument("--out", type=Path, default=RESULTS_DIR, help="results folder")
    return parser


async def _style(args: argparse.Namespace) -> int:
    provider: LLMProvider
    if args.no_network:
        provider = FakeProvider()
    else:
        router = ProviderRegistry.from_settings(eval_settings()).router(args.provider)
        if router is None:
            print(
                "No AI provider is configured: set ANTHROPIC_API_KEY, or use --no-network.", file=sys.stderr
            )
            return 2
        provider = router
    results = await run_style_eval(provider, args.runs, args.fixtures)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{date.today().isoformat()}-style.json"
    path.write_text(json.dumps(style_json(results), indent=2) + "\n")
    print("\n".join([*style_summary(results), "", f"Saved {path}"]))
    return 0 if all(r.run_passed(run) for r in results for run in r.runs) else 1


def eval_settings() -> Settings:
    """The server's settings (keys, budget, providers.yaml). The harness never checks access tokens, so it
    runs without TOKEN_HASH_SECRET."""
    values: dict[str, Any] = {
        "token_hash_secret": os.environ.get("TOKEN_HASH_SECRET") or "unused-by-the-eval-harness-00000000"
    }
    return Settings(**values)


def _refuse(request: httpx.Request) -> httpx.Response:
    raise RuntimeError(f"--no-network run tried to fetch {request.url}")


async def _accuracy(args: argparse.Namespace) -> int:
    provider: LLMProvider
    if args.no_network:
        provider = FakeProvider()
    else:
        router = ProviderRegistry.from_settings(eval_settings()).router(args.provider)
        if router is None:
            print(
                "No AI provider is configured: set ANTHROPIC_API_KEY, or use --no-network.", file=sys.stderr
            )
            return 2
        provider = router
    result = await run_accuracy_eval(provider, args.runs, args.fixtures)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{date.today().isoformat()}-accuracy.json"
    path.write_text(json.dumps(accuracy_json(result), indent=2, ensure_ascii=False) + "\n")
    print("\n".join([*accuracy_summary(result), "", f"Saved {path}"]))
    return 0 if result.passed else 1


def _issues(args: argparse.Namespace) -> int:
    data = json.loads(args.results.read_text())
    shown = 0
    for course in data.get("courses", []):
        for review in course.get("critic_issues") or []:
            for issue in review["issues"]:
                if args.kind and issue["kind"] != args.kind:
                    continue
                shown += 1
                print(
                    f"{course['name']} round {review['round']} ({review['prompt']}) {issue['itemId']} "
                    f"[{issue['kind']}, {issue['severity']}, {issue['part']}]\n"
                    f"    problem: {issue['problem']}\n    fix: {issue['fix']}"
                )
    print(f"{shown} issues")
    return 0


async def _run(args: argparse.Namespace) -> int:
    if (args.resume_from is None) != (args.rerun_from is None):
        print("--resume-from and --rerun-from go together.", file=sys.stderr)
        return 2
    settings = eval_settings()
    configure_logging("warning")
    adapters: list[SourceAdapter]
    provider: LLMProvider
    if args.no_network:
        provider_name, provider = "fake", FakeProvider()
        adapters = [FixedSourcesAdapter()]
        http = httpx.AsyncClient(transport=httpx.MockTransport(_refuse))
    else:
        router = ProviderRegistry.from_settings(settings).router(args.provider)
        if router is None:
            print(
                "No AI provider is configured: set ANTHROPIC_API_KEY, or use --no-network.", file=sys.stderr
            )
            return 2
        provider_name, provider = router.name, router
        adapters = adapters_for(settings)
        http = httpx.AsyncClient()
    setup = EvalSetup(
        settings=settings,
        provider=provider,
        adapters=adapters,
        http=http,
        network=not args.no_network,
        mock_content=args.no_network,
        rubric=args.rubric is not None,
        rubric_all=args.rubric == "all",
        replay=Replay(args.resume_from, args.rerun_from) if args.resume_from is not None else None,
    )
    results = []
    stem = date.today().isoformat() + (f"-{args.label}" if args.label else "")
    args.out.mkdir(parents=True, exist_ok=True)
    async with http:
        for golden in by_name(args.only):
            print(f"building {golden.name} ...", flush=True)
            try:
                result, pkg, stages = await build(golden, setup)
            except ReplayError as exc:
                print(f"Can't replay: {exc}", file=sys.stderr)
                return 2
            results.append(result)
            if args.save_stages:
                folder = args.out / f"{stem}-stages"
                folder.mkdir(exist_ok=True)
                (folder / f"{golden.name}.json").write_text(stages_file(golden, stages))
            if args.save_packages and pkg is not None:
                folder = args.out / f"{stem}-packages"
                folder.mkdir(exist_ok=True)
                (folder / f"{golden.name}.json").write_text(pkg.model_dump_json(by_alias=True, indent=2))
    report = to_json(results, provider=provider_name, network=setup.network, today=date.today())
    path = args.out / f"{stem}.json"
    previous = previous_results(args.out, path)
    path.write_text(json.dumps(report, indent=2) + "\n")
    print("\n".join([*summary(results), "", *compare(report, previous), "", f"Saved {path}"]))
    return 0 if report["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "issues":
        return _issues(args)
    if args.command == "accuracy":
        return asyncio.run(_accuracy(args))
    return asyncio.run(_style(args) if args.command == "style" else _run(args))


if __name__ == "__main__":
    raise SystemExit(main())
