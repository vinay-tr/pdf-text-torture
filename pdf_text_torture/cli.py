from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from . import __version__
from .cases import CASES
from .check import problems
from .compare import explain
from .corpus import generate, load
from .runner import Result, run_case


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdf-text-torture",
        description="Small PDFs that break text extractors, with the text you should get.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list", help="list the cases")
    listing.add_argument("--json", action="store_true", help="print the cases as JSON")

    make = commands.add_parser("generate", help="write the PDFs and their JSON ground truth")
    make.add_argument("directory", type=Path)

    check = commands.add_parser("check", help="check the structure of generated PDFs")
    check.add_argument("directory", type=Path)

    run = commands.add_parser(
        "run", help="run an extractor on every case and compare its output",
        usage="pdf-text-torture run [options] -- COMMAND [ARG ...]",
        epilog="{pdf} in the command becomes the PDF path (appended if absent). With {out}, "
               "text is read from that file instead of stdout. No shell is involved. "
               "Exit status: 0 all passed, 1 some failed, 2 usage error.")
    run.add_argument("--case", action="append", default=[], metavar="ID",
                     help="run only this case (repeatable)")
    run.add_argument("--allow", action="append", default=[], metavar="ID",
                     help="known failure: report it but do not fail the run (repeatable)")
    run.add_argument("--strict", action="store_true",
                     help="count 'compat' results (equal only after NFKC) as failures")
    run.add_argument("--corpus", type=Path, metavar="DIR",
                     help="use the PDFs and JSON in DIR instead of the built-in cases")
    run.add_argument("--timeout", type=float, default=60, metavar="SEC",
                     help="per-case limit (default 60)")
    run.add_argument("--json", action="store_true", help="print results as JSON")
    run.add_argument("--quiet", action="store_true", help="omit the per-failure details")
    run.add_argument("extractor", nargs=argparse.REMAINDER, metavar="COMMAND")
    return parser


def _list(as_json: bool = False) -> int:
    if as_json:
        fields = ("id", "category", "title", "recovery", "expected", "why")
        print(json.dumps([{f: getattr(c, f) for f in fields} for c in CASES], ensure_ascii=False, indent=2))
        return 0
    for case in CASES:
        print(f"{case.id:<28} {case.recovery:<11} {case.title}")
    return 0


def _check(directory: Path) -> int:
    paths = sorted(directory.glob("*.pdf"))
    if not paths:
        raise ValueError(f"no PDFs in {directory}")
    bad = 0
    for path in paths:
        issues = problems(path.read_bytes())
        bad += bool(issues)
        print(f"{'BAD' if issues else 'ok ':<4}{path.name}" + "".join(f"\n      {i}" for i in issues))
    print(f"{len(paths) - bad}/{len(paths)} well-formed")
    return 1 if bad else 0


def _run(args: argparse.Namespace) -> int:
    template = args.extractor[1:] if args.extractor[:1] == ["--"] else args.extractor
    if not template:
        raise ValueError("no extractor command; try: run -- pdftotext {pdf} -")
    with tempfile.TemporaryDirectory(prefix="pdf-text-torture-") as scratch:
        directory = args.corpus
        if directory is None:
            directory = Path(scratch)
            generate(directory)
        loaded = load(directory)
        if not loaded:
            raise ValueError(f"no ground-truth JSON in {directory}")
        unknown = {*args.case, *args.allow} - {record["id"] for _, record in loaded}
        if unknown:
            raise ValueError(f"unknown case: {', '.join(sorted(unknown))}")
        results = [run_case(template, pdf, record, args.timeout)
                   for pdf, record in loaded if not args.case or record["id"] in args.case]
    return _report(results, args)


def _report(results: list[Result], args: argparse.Namespace) -> int:
    def passed(result: Result) -> bool:
        status = result.verdict.status
        return status == "exact" or (status == "compat" and not args.strict)

    failures = [r for r in results if not passed(r)]
    blocking = [r for r in failures if r.record["id"] not in args.allow]
    if args.json:
        print(json.dumps({
            "passed": len(results) - len(failures),
            "total": len(results),
            "ok": not blocking,
            "results": [{
                "id": r.record["id"], "recovery": r.record["recovery"],
                "status": r.verdict.status, "passed": passed(r),
                "allowed": r.record["id"] in args.allow, "symptom": r.verdict.symptom,
                "similarity": round(r.verdict.similarity, 3),
                "expected": r.record["expected"], "output": r.output,
            } for r in results],
        }, ensure_ascii=False, indent=2))
        return 1 if blocking else 0

    for r in results:
        known = r.record["id"] in args.allow
        if passed(r):
            label = "PASS"
        else:
            label = "KNOWN" if known else "ERROR" if r.verdict.status == "error" else "FAIL"
        note = r.verdict.symptom
        if r.verdict.status == "fail" and r.record["recovery"] != "impossible":
            note += f" ({r.verdict.similarity:.0%} similar)"
        if known and passed(r):
            note = "now passes, drop its --allow"
        print(f"{label:<6}{r.record['id']:<28} {r.record['recovery']:<11} {note}".rstrip())
        if label == "FAIL" and not args.quiet:
            for line in explain(r.record, r.output):
                print(f"        {line}")
    summary = f"\n{len(results) - len(failures)}/{len(results)} passed"
    if len(failures) > len(blocking):
        summary += f", {len(failures) - len(blocking)} known failure(s) allowed"
    print(summary)
    return 1 if blocking else 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = _parser().parse_args(argv)
    try:
        if args.command == "list":
            return _list(args.json)
        if args.command == "generate":
            written = generate(args.directory)
            print(f"wrote {len(written)} PDFs and {len(written)} JSON files to {args.directory}")
            return 0
        if args.command == "check":
            return _check(args.directory)
        return _run(args)
    except (OSError, ValueError) as error:
        print(f"pdf-text-torture: {error}", file=sys.stderr)
        return 2
