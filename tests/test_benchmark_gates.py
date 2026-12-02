"""Benchmark corpus integrity and release-gate logic."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.run_benchmarks import (  # noqa: E402
    CASE_MODULES,
    evaluate_gates,
    load_case,
)


def _passing_case(**overrides):
    case = {"id": "x", "state": "completed", "failed": 0,
            "determinate_rate": 1.0, "verdict": "match_on_measured_cases"}
    case.update(overrides)
    return case


def test_corpus_cases_import_and_expose_apps():
    assert CASE_MODULES
    for module_name in CASE_MODULES:
        case = load_case(module_name)
        assert case["id"] and case["title"]
        assert case["scope"]["reset_path"]
        module = importlib.import_module(f"benchmarks.targets.{module_name}")
        assert module.app is not None


def test_gates_pass_on_clean_results():
    assert evaluate_gates({"cases": [_passing_case()]}) == []


def test_gates_fail_on_each_regression_kind():
    assert evaluate_gates({"cases": []})
    assert evaluate_gates({"cases": [_passing_case(state="failed")]})
    assert evaluate_gates({"cases": [_passing_case(failed=2)]})
    assert evaluate_gates({"cases": [_passing_case(determinate_rate=0.5)]})
    assert evaluate_gates({"cases": [_passing_case(verdict="mismatch")]})
