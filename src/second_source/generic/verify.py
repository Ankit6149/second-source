"""Differential verification: reference vs candidate on held-out steps.

Success bodies must match exactly after volatile normalization. Error
bodies must match on status and structural signature (keys + leaf
types) because human-readable error text legitimately varies; the
report keeps both bodies so nothing is hidden.
"""
from __future__ import annotations

from typing import Any

from .normalize import normalize


def _error_signature(value: Any, depth: int = 0) -> Any:
    # Depth-capped: nested echoes of the offending payload (e.g. FastAPI's
    # `input`) legitimately differ per case and must not fail the match.
    if depth >= 2 and isinstance(value, (dict, list)):
        return "<object>" if isinstance(value, dict) else "<array>"
    if isinstance(value, dict):
        return {k: _error_signature(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_error_signature(value[0], depth + 1)] if value else []
    if isinstance(value, str):
        return "<str>"
    if isinstance(value, bool):
        return "<bool>"
    if isinstance(value, (int, float)):
        return "<num>"
    return value


def compare_runs(reference: list[dict[str, Any]],
                 candidate: list[dict[str, Any]]) -> dict[str, Any]:
    cand_by_name = {row["name"]: row for row in candidate}
    passed = failed = indeterminate = 0
    mismatches: list[dict[str, Any]] = []
    details: list[dict[str, Any]] = []
    for ref in reference:
        name = ref["name"]
        cand = cand_by_name.get(name)
        row: dict[str, Any] = {"step": name, "intent": ref.get("intent", "")}
        if ref.get("transport_error") or ref.get("binding_failed"):
            indeterminate += 1
            row["result"] = "indeterminate"
            row["reason"] = "reference unreachable or binding failed"
            details.append(row)
            continue
        if cand is None or cand.get("transport_error") or cand.get("binding_failed"):
            # A candidate that never executed is a candidate failure,
            # never an indeterminate result the verdict can absorb.
            failed += 1
            row["result"] = "failed"
            row["reason"] = ("candidate step missing" if cand is None
                             else "candidate step failed to execute")
            cand_status = int(cand["status"]) if cand is not None else None
            row.update({"reference_status": int(ref["status"]),
                        "candidate_status": cand_status})
            mismatches.append({
                "step": name, "intent": ref.get("intent", ""),
                "reference_status": int(ref["status"]),
                "candidate_status": cand_status,
                "reference": ref.get("normalized", normalize(ref.get("body"))),
                "candidate": (cand.get("normalized", normalize(cand.get("body")))
                              if cand is not None else None),
                "reason": row["reason"],
            })
            details.append(row)
            continue
        ref_status, cand_status = int(ref["status"]), int(cand["status"])
        ref_norm = ref.get("normalized", normalize(ref.get("body")))
        cand_norm = cand.get("normalized", normalize(cand.get("body")))
        if ref_status >= 400:
            same = (ref_status == cand_status and
                    _error_signature(ref_norm) == _error_signature(cand_norm))
        else:
            same = ref_status == cand_status and ref_norm == cand_norm
        if same:
            passed += 1
            row["result"] = "passed"
        else:
            failed += 1
            row["result"] = "failed"
            mismatches.append({
                "step": name, "intent": ref.get("intent", ""),
                "reference_status": ref_status, "candidate_status": cand_status,
                "reference": ref_norm, "candidate": cand_norm,
            })
        row.update({"reference_status": ref_status,
                    "candidate_status": cand_status})
        details.append(row)
    total = passed + failed + indeterminate
    determinate = passed + failed
    if passed and not failed and not indeterminate:
        verdict = "match_on_measured_cases"
    elif passed:
        verdict = "partial_match"
    else:
        verdict = "cannot_verify"
    return {
        "verdict": verdict,
        "passed": passed, "failed": failed,
        "indeterminate": indeterminate, "total": total,
        "determinate": determinate,
        "determinate_rate": round(determinate / total, 6) if total else 0.0,
        "score": f"{passed}/{total}",
        "mismatches": mismatches,
        "details": details,
    }
