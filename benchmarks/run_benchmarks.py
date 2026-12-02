"""Run the public Second Source benchmark corpus.

Usage (from the repository root)::

    python -m benchmarks.run_benchmarks

Each case boots its target in a managed sandbox process, runs a full
investigation, and records the held-out verification summary. Every
case is published, including failures; the release gates below decide
the exit code. Results land in ``benchmarks/results/latest.json`` and
``benchmarks/SCOREBOARD.md``.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_SRC = ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from second_source.generic.sandbox import (  # noqa: E402
    ProcessSandbox,
    ProcessTargetConfig,
)
from second_source.generic.scope import GenericScope, PersonaScope  # noqa: E402
from second_source.generic.service import InvestigationService  # noqa: E402

CASE_MODULES = ["notes_quirks", "paginated_widgets", "auth_items"]
MIN_DETERMINATE_RATE = 0.98
REQUIRED_VERDICT = "match_on_measured_cases"


def load_case(module_name: str) -> dict[str, Any]:
    module = importlib.import_module(f"benchmarks.targets.{module_name}")
    return dict(module.CASE)


def evaluate_gates(payload: dict[str, Any]) -> list[str]:
    """Release gates over benchmark results (empty list = pass)."""
    failures: list[str] = []
    cases = payload.get("cases") or []
    if not cases:
        return ["no benchmark cases ran"]
    for case in cases:
        case_id = case.get("id", "?")
        if case.get("state") != "completed":
            failures.append(
                f"{case_id}: run ended in state {case.get('state')!r} "
                f"({case.get('error') or 'no error recorded'})")
            continue
        if (case.get("failed") or 0) > 0:
            failures.append(
                f"{case_id}: {case['failed']} held-out case(s) failed")
        rate = case.get("determinate_rate")
        if rate is None or rate < MIN_DETERMINATE_RATE:
            failures.append(
                f"{case_id}: determinate rate {rate} below "
                f"{MIN_DETERMINATE_RATE}")
        if case.get("verdict") != REQUIRED_VERDICT:
            failures.append(
                f"{case_id}: verdict {case.get('verdict')!r} is not "
                f"{REQUIRED_VERDICT!r}")
    return failures


def run_case(module_name: str) -> dict[str, Any]:
    case = load_case(module_name)
    saved_env = {key: os.environ.get(key) for key in case.get("env", {})}
    for key, value in case.get("env", {}).items():
        os.environ[key] = value
    sandbox = ProcessSandbox(ProcessTargetConfig(
        argv=[sys.executable, "-m", "uvicorn",
              f"benchmarks.targets.{module_name}:app",
              "--host", "127.0.0.1", "--port", "{port}"],
        cwd=ROOT, health_path="/health", ready_timeout_s=30.0))
    result: dict[str, Any] = {"id": case["id"], "title": case["title"]}
    try:
        sandbox.start()
        with tempfile.TemporaryDirectory(
                prefix=f"ss-bench-{case['id']}-") as tmp:
            service = InvestigationService(root=Path(tmp))
            scope = GenericScope(
                name=f"bench-{case['id']}", base_url=sandbox.base_url,
                personas=tuple(PersonaScope(**persona)
                               for persona in case.get("personas", [])),
                **case.get("scope", {}))
            created = service.create(scope)
            started = time.perf_counter()
            report = service.run(created["id"], seed=7)
            duration = time.perf_counter() - started
        verification = report.get("verification", {})
        result.update(
            state=report.get("state"),
            verdict=verification.get("verdict"),
            score=verification.get("score"),
            passed=verification.get("passed", 0),
            failed=verification.get("failed", 0),
            indeterminate=verification.get("indeterminate", 0),
            total=verification.get("total", 0),
            determinate_rate=verification.get("determinate_rate"),
            requests_made=report.get("requests_made"),
            spec_sha256=report.get("spec_sha256"),
            duration_s=round(duration, 1))
    except Exception as err:  # publish the failure, keep the suite going
        result.update(state="error", error=f"{type(err).__name__}: {err}")
    finally:
        sandbox.stop()
        for key, value in saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    return result


def render_scoreboard(payload: dict[str, Any]) -> str:
    gates = payload.get("gates", {})
    lines = [
        "# Second Source benchmark scoreboard",
        "",
        "Every case is a full investigation against a target Second "
        "Source has never seen the source of. Scores are held-out "
        "verification results: passed/total behavioral cases, measured "
        "after the model is frozen. Indeterminate cases never count as "
        "passes, and every case is published, pass or fail.",
        "",
        f"- Generated: {payload.get('generated_at')}",
        f"- Release gates: **{'PASS' if gates.get('passed') else 'FAIL'}**",
        "",
        "| Case | Held-out score | Passed | Failed | Indeterminate | "
        "Determinate rate | Verdict | Requests | Duration (s) |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
    ]
    for case in payload.get("cases", []):
        rate = case.get("determinate_rate")
        rate_text = f"{rate:.3f}" if isinstance(rate, (int, float)) else "n/a"
        lines.append(
            f"| {case.get('title') or case.get('id')} "
            f"| {case.get('score') or 'n/a'} "
            f"| {case.get('passed', 'n/a')} "
            f"| {case.get('failed', 'n/a')} "
            f"| {case.get('indeterminate', 'n/a')} "
            f"| {rate_text} "
            f"| {case.get('verdict') or case.get('state')} "
            f"| {case.get('requests_made', 'n/a')} "
            f"| {case.get('duration_s', 'n/a')} |")
    lines += ["", "## Gates", ""]
    if gates.get("passed"):
        lines.append("All release gates passed.")
    else:
        for failure in gates.get("failures", []):
            lines.append(f"- FAIL: {failure}")
    lines += [
        "",
        "Regenerate with `python -m benchmarks.run_benchmarks` from the "
        "repository root. Machine-readable results: "
        "`benchmarks/results/latest.json`.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results-dir", default=str(ROOT / "benchmarks" / "results"),
        help="directory for latest.json (default: benchmarks/results)")
    parser.add_argument(
        "--scoreboard",
        default=str(ROOT / "benchmarks" / "SCOREBOARD.md"),
        help="scoreboard markdown path (default: benchmarks/SCOREBOARD.md)")
    args = parser.parse_args()

    cases = []
    for module_name in CASE_MODULES:
        result = run_case(module_name)
        cases.append(result)
        print(f"[{result['id']}] state={result.get('state')} "
              f"score={result.get('score')} "
              f"verdict={result.get('verdict')}")
    payload: dict[str, Any] = {
        "schema": "second-source-benchmarks/1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cases": cases,
    }
    failures = evaluate_gates(payload)
    payload["gates"] = {"passed": not failures, "failures": failures}

    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "latest.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    Path(args.scoreboard).write_text(
        render_scoreboard(payload), encoding="utf-8")
    print(f"results: {results_dir / 'latest.json'}")
    print(f"scoreboard: {args.scoreboard}")
    if failures:
        for failure in failures:
            print(f"GATE FAIL: {failure}")
        return 1
    print("all benchmark gates passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
