"""CLI ``telemetry-checker`` — roda o harness e reprova com exit code (gate de CI).

    telemetry-checker run --scenarios pacote.modulo:spec --format sarif --out r.sarif
    telemetry-checker report finding.json --format markdown

``--scenarios`` aponta para ``modulo:attr`` onde ``attr`` é um callable que retorna
``(scenarios, provider)`` (ou já a própria tupla).
"""

import argparse
import importlib
import json
import os
import sys
from typing import Any, List, Optional

from .config import load_config
from .reporting.finding import from_dict, to_json
from .reporting.junit import to_junit_xml
from .reporting.markdown import to_markdown
from .reporting.sarif import to_sarif_json

_FORMATS = ["text", "json", "markdown", "junit", "sarif"]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="telemetry-checker")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="roda cenários do harness e aplica o gate")
    run.add_argument("--scenarios", required=True, help="modulo:attr -> (scenarios, provider)")
    run.add_argument("--format", default="text", choices=_FORMATS)
    run.add_argument("--out", help="arquivo de saída (padrão: stdout)")
    run.add_argument("--config", help="caminho de um pyproject.toml")
    run.add_argument("--max-queries", type=int)
    run.add_argument("--nplusone-min-repeats", type=int)
    run.add_argument("--fail-on", choices=["count", "nplusone", "both"])

    rep = sub.add_parser("report", help="re-renderiza um finding JSON em outro formato")
    rep.add_argument("file")
    rep.add_argument("--format", default="markdown", choices=_FORMATS)
    rep.add_argument("--out")

    return parser


def _load_scenarios(ref: str):
    module_name, sep, attr = ref.partition(":")
    if not sep:
        raise SystemExit(f"--scenarios inválido: {ref!r} (use 'modulo:attr')")
    obj = getattr(importlib.import_module(module_name), attr)
    scenarios, provider = obj() if callable(obj) else obj
    return scenarios, provider


def _text_summary(obj: Any) -> str:
    status = "PASSOU" if obj.passed else "REPROVOU"
    lines = [f"telemetry-checker: {status}"]
    results = getattr(obj, "results", None)
    if results is not None:
        for sr in results:
            mark = "ok" if sr.result.passed else "FALHOU"
            lines.append(f"  - {sr.name}: {mark} ({sr.result.total_count} queries, "
                         f"{len(sr.result.violations)} violação(ões))")
    else:
        lines.append(f"  {obj.total_count} queries, {len(obj.violations)} violação(ões)")
    return "\n".join(lines)


def _render(obj: Any, fmt: str) -> str:
    if fmt == "json":
        return to_json(obj)
    if fmt == "markdown":
        return to_markdown(obj)
    if fmt == "junit":
        return to_junit_xml(obj)
    if fmt == "sarif":
        return to_sarif_json(obj)
    return _text_summary(obj)


def _emit(text: str, out: Optional[str]) -> None:
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        return
    try:
        print(text)
    except UnicodeEncodeError:
        # console legado (ex.: cp1252 no Windows) não codifica emojis do relatório
        buffer = getattr(sys.stdout, "buffer", None)
        if buffer is not None:
            buffer.write((text + "\n").encode("utf-8", errors="replace"))
        else:  # pragma: no cover
            print(text.encode("ascii", errors="replace").decode("ascii"))


def run_cli(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)

    if args.command == "run":
        from .harness import run_harness

        config_path = args.config or ("pyproject.toml" if os.path.exists("pyproject.toml") else None)
        config = load_config(
            config_path,
            max_queries=args.max_queries,
            nplusone_min_repeats=args.nplusone_min_repeats,
            fail_on=args.fail_on,
        )
        scenarios, provider = _load_scenarios(args.scenarios)
        report = run_harness(scenarios, provider, config)
        _emit(_render(report, args.format), args.out)
        return 0 if report.passed else 1

    if args.command == "report":
        with open(args.file, encoding="utf-8") as fh:
            obj = from_dict(json.load(fh))
        _emit(_render(obj, args.format), args.out)
        return 0 if obj.passed else 1

    return 2  # pragma: no cover


def main() -> None:
    sys.exit(run_cli())


if __name__ == "__main__":  # pragma: no cover
    main()
