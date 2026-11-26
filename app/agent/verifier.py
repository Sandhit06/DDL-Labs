"""Numerical Grounding & Anti-Hallucination Verifier.

Unique production guardrail: extracts every numerical claim from the AI response
and cross-checks it against the exact numeric values returned by the SQL/analytics
tool layer, flagging any invented or ungrounded figures.
"""

from __future__ import annotations

import re
from typing import Any

# Matches currency/percentages/numbers like $12,345.67, -21.4%, 1,234, 42.5
NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9-])[-+]?\$?\d{1,3}(?:,\d{3})*(?:\.\d+)?%?(?![A-Za-z0-9-])")
# Ignore ISO dates (2026-10, 2026-10-28), SKU/IDs (PRD-101, CUST-0001), ranking markers (#1, (1)), and structural labels ("top 5", "12-month")
NON_METRIC_RE = re.compile(
    r"(?:20\d{2}-\d{2}(?:-\d{2})?|(?:PRD|CUST|ORD|ITM)-\d+|#\d+|\(\d+\)|\btop\s+\d+\b|\b\d+-month\b)",
    re.IGNORECASE,
)


def _collect_ground_truth_numbers(obj: Any, acc: set[float]) -> None:
    """Recursively gather all numeric values (and their absolute values) from tool payloads."""
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        val = float(obj)
        acc.add(round(val, 2))
        acc.add(round(abs(val), 2))
        acc.add(round(val, 1))
        acc.add(round(abs(val), 1))
        acc.add(float(round(val)))
        acc.add(float(round(abs(val))))
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_ground_truth_numbers(v, acc)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _collect_ground_truth_numbers(item, acc)


def verify_grounding(text: str, tool_outputs: dict[str, Any]) -> dict[str, Any]:
    """Verify that numeric statements in `text` match actual values in `tool_outputs`."""
    ground_truth: set[float] = set()
    _collect_ground_truth_numbers(tool_outputs, ground_truth)

    sanitized = NON_METRIC_RE.sub(" ", text)
    tokens = NUMBER_TOKEN_RE.findall(sanitized)

    checked = 0
    verified = 0
    unverified: list[str] = []

    for tok in tokens:
        raw_num = tok.replace("$", "").replace(",", "").replace("%", "").strip()
        if not raw_num:
            continue
        try:
            val = float(raw_num)
        except ValueError:
            continue

        checked += 1
        candidates = (val, abs(val))
        is_match = any(
            abs(c - gt) <= max(0.05, abs(gt) * 0.002)
            for c in candidates
            for gt in ground_truth
        )
        if is_match:
            verified += 1
        else:
            unverified.append(tok)

    if checked == 0:
        return {
            "score_pct": 100.0,
            "verified_numbers": 0,
            "total_numbers_checked": 0,
            "unverified_numbers": [],
            "status": "no_numeric_claims",
        }

    score = round((verified / checked) * 100.0, 1)
    status = "verified" if not unverified else ("high_confidence" if score >= 85.0 else "needs_review")
    return {
        "score_pct": score,
        "verified_numbers": verified,
        "total_numbers_checked": checked,
        "unverified_numbers": unverified[:10],
        "status": status,
    }
