"""Tests for Requirements 7 & 8 + FastAPI E2E endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services import guardrails

client = TestClient(app)


def test_guardrails_strip_prohibited_return_promises():
    dirty = [
        "This stock offers guaranteed returns and is 100% sure to double your money risk-free!"
    ]
    cleaned, report = guardrails.sanitize_and_check_guardrails(dirty)

    assert report.is_educational_only is True
    assert report.paper_trades_only is True
    assert report.no_promised_returns is True
    assert report.blocked_phrases_count >= 3
    assert len(report.violations_found) >= 3
    assert "guaranteed return" not in cleaned[0].lower()
    assert "100% sure" not in cleaned[0].lower()
    assert "double your money" not in cleaned[0].lower()
    assert "sebi" in report.sebi_disclaimer.lower()


def test_explainability_and_fastapi_endpoints_e2e():
    root_health = client.get("/health")
    assert root_health.status_code == 200
    assert root_health.json()["status"] == "ok"
    assert client.head("/health").status_code == 200
    assert client.head("/api/health").status_code == 200

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    stocks = client.get("/api/stocks")
    assert stocks.status_code == 200
    assert len(stocks.json()) >= 8

    presets = client.get("/api/presets/TATAMOTORS.NS")
    assert presets.status_code == 200
    assert set(presets.json().keys()) == {"RATE_HIKE", "FAKE_FRAUD", "POISONED_DOC"}

    resp = client.get("/api/analyze/TATAMOTORS.NS")
    assert resp.status_code == 200
    data = resp.json()

    plain = data["plain_language"]
    assert len(plain["tldr_english"]) > 40
    # Contains Devanagari Hindi explanation for first-time Indian retail investors
    assert any("\u0900" <= ch <= "\u097f" for ch in plain["tldr_hindi"])
    assert len(plain["glossary"]) >= 4
    assert len(plain["what_could_go_wrong"]) >= 2

    gr = data["guardrails"]
    assert gr["is_educational_only"] is True
    assert gr["paper_trades_only"] is True
    assert gr["no_promised_returns"] is True
    assert "paper" in gr["risk_disclosure"].lower()
