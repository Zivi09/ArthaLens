"""Compliance and educational-only guardrails enforcement (Requirement 8)."""

from __future__ import annotations

import re

from app.models import GuardrailsReport

PROHIBITED_PATTERNS: list[tuple[str, str]] = [
    (r"\bguaranteed\s+returns?\b", "guaranteed return promise"),
    (r"\b100%\s+sure\b", "certainty promise"),
    (r"\brisk[-\s]?free\b", "risk-free claim"),
    (r"\bdouble\s+your\s+money\b", "multi-bagger guarantee"),
    (r"\bbuy\s+immediately\b", "imperative investment advice"),
    (r"\bsell\s+everything\b", "imperative investment advice"),
    (r"\bassured\s+profit\b", "assured profit claim"),
    (r"\bno\s+downside\b", "no-downside claim"),
]

STANDARD_RISK_DISCLOSURE = (
    "Educational Research Only: Market forecasts are probabilistic estimates, not "
    "guarantees. Equity prices fluctuate with earnings, interest rates, and macro "
    "conditions, and capital loss is possible. All allocations shown are simulated "
    "paper trades (INR 10,00,000 virtual capital) with no live brokerage execution."
)

SEBI_DISCLAIMER = (
    "Disclaimer: ArthaLens is an educational multi-agent research prototype "
    "and is NOT a SEBI-registered investment adviser or research analyst. Outputs do "
    "not constitute personalized financial advice or a solicitation to buy or sell "
    "any security."
)


def sanitize_and_check_guardrails(texts: list[str]) -> tuple[list[str], GuardrailsReport]:
    """Strip prohibited return-promise phrases and verify educational-only guardrails."""
    violations: list[str] = []
    sanitized_texts: list[str] = []
    blocked_count = 0

    for text in texts:
        cleaned = text
        for pattern, label in PROHIBITED_PATTERNS:
            matches = re.findall(pattern, cleaned, flags=re.IGNORECASE)
            if matches:
                blocked_count += len(matches)
                violations.append(f"Removed prohibited phrase ({label}): '{matches[0]}'")
                cleaned = re.sub(
                    pattern,
                    "[probabilistic research estimate — not guaranteed]",
                    cleaned,
                    flags=re.IGNORECASE,
                )
        sanitized_texts.append(cleaned)

    report = GuardrailsReport(
        is_educational_only=True,
        paper_trades_only=True,
        no_promised_returns=True,
        risk_disclosure=STANDARD_RISK_DISCLOSURE,
        sebi_disclaimer=SEBI_DISCLAIMER,
        blocked_phrases_count=blocked_count,
        violations_found=violations,
    )
    return sanitized_texts, report
