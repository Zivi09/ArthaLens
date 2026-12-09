"""FastAPI entrypoint and end-to-end orchestration pipeline for ArthaLens."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from dotenv import load_dotenv
import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import Field

from app.middleware import HardeningMiddleware
from app.models import (
    AnalysisResponse,
    AnalyzeRequest,
    CitedClaim,
    InvestorProfile,
    ShockInjectionRequest,
)
from app.services import (
    citations,
    debate_engine,
    guardrails,
    manipulation,
    nse_feed,
    portfolio,
)

load_dotenv()

_START_TIME = time.monotonic()


async def _keep_alive_loop(target_url: str, interval_seconds: int) -> None:
    """Periodically ping the public health URL when running on Render."""
    ping_url = f"{target_url.rstrip('/')}/health"
    async with httpx.AsyncClient(timeout=10.0) as client:
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await client.get(ping_url)
            except Exception:
                pass


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    keep_alive_url = (
        os.getenv("KEEP_ALIVE_URL", "").strip()
        or os.getenv("RENDER_EXTERNAL_URL", "").strip()
    )
    task: Optional[asyncio.Task[Any]] = None
    if keep_alive_url:
        try:
            interval = max(60, int(os.getenv("KEEP_ALIVE_INTERVAL_SECONDS", "600")))
        except ValueError:
            interval = 600
        task = asyncio.create_task(_keep_alive_loop(keep_alive_url, interval))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="ArthaLens — Verifiable Multi-Agent Equity Research",
    version="1.0.0",
    description=(
        "Educational multi-agent NSE equity research prototype with adversarial "
        "manipulation quarantine, verbatim citation auditing, and risk-managed paper portfolios."
    ),
    lifespan=_lifespan,
)

_cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins or ["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "HEAD", "POST"],
    allow_headers=["Content-Type"],
)
app.add_middleware(HardeningMiddleware)


class ShockAnalyzeBody(ShockInjectionRequest):
    """ShockInjectionRequest optionally carrying timeframe, capital, and profile overrides."""

    timeframe_weeks: Optional[int] = Field(default=None, ge=1, le=26)
    capital_inr: Optional[float] = Field(default=None, ge=10_000.0, le=100_000_000.0)
    risk_profile: InvestorProfile = "BALANCED"


def _normalize_ticker(raw_ticker: str) -> str:
    """Normalize NSE ticker symbol (e.g., 'reliance' -> 'RELIANCE.NS', 'sbin' -> 'SBIN.NS')."""
    cleaned = (raw_ticker or "").strip().upper()
    if not cleaned:
        return "RELIANCE.NS"
    if "." not in cleaned and not cleaned.startswith("^"):
        return f"{cleaned}.NS"
    return cleaned


def _audit_all_claims(
    debate_turns: list[Any],
    key_drivers: list[CitedClaim],
    trusted_docs: list[Any],
    quarantined_ids: set[str],
) -> Any:
    """Audit all CitedClaims across debate turns and forecast key_drivers."""
    all_claims: list[CitedClaim] = []
    turn_slices: list[tuple[int, int]] = []

    for turn in debate_turns:
        start = len(all_claims)
        all_claims.extend(turn.thesis_points)
        turn_slices.append((start, len(all_claims)))

    drivers_start = len(all_claims)
    all_claims.extend(key_drivers)
    drivers_end = len(all_claims)

    audited_claims, citation_audit = citations.audit_claims(
        all_claims,
        trusted_docs,
        quarantined_ids=quarantined_ids,
    )

    for turn, (start, end) in zip(debate_turns, turn_slices):
        turn.thesis_points = audited_claims[start:end]

    updated_drivers = audited_claims[drivers_start:drivers_end]
    return updated_drivers, citation_audit


def _apply_guardrails_to_outputs(
    debate_turns: list[Any],
    forecast: Any,
    plain_language: Any,
) -> Any:
    """Collect, sanitize, and re-attach all user-facing narrative texts under compliance guardrails."""
    texts: list[str] = []

    def _add(text: str) -> int:
        idx = len(texts)
        texts.append(text)
        return idx

    idx_headline = _add(forecast.headline)
    idx_shock_note = _add(forecast.shock_delta_note) if forecast.shock_delta_note else None
    idx_triggers = [_add(item) for item in forecast.invalidation_triggers]
    idx_tldr_en = _add(plain_language.tldr_english)
    idx_tldr_hi = _add(plain_language.tldr_hindi)
    idx_wrong = [_add(item) for item in plain_language.what_could_go_wrong]

    turn_indices: list[tuple[int, list[int]]] = []
    for turn in debate_turns:
        r_idx = _add(turn.rebuttal)
        c_idxs = [_add(cl.text) for cl in turn.thesis_points]
        turn_indices.append((r_idx, c_idxs))

    driver_indices = [_add(cl.text) for cl in forecast.key_drivers]

    sanitized, report = guardrails.sanitize_and_check_guardrails(texts)

    forecast.headline = sanitized[idx_headline]
    if idx_shock_note is not None:
        forecast.shock_delta_note = sanitized[idx_shock_note]
    forecast.invalidation_triggers = [sanitized[i] for i in idx_triggers]

    plain_language.tldr_english = sanitized[idx_tldr_en]
    plain_language.tldr_hindi = sanitized[idx_tldr_hi]
    plain_language.what_could_go_wrong = [sanitized[i] for i in idx_wrong]

    for turn, (r_idx, c_idxs) in zip(debate_turns, turn_indices):
        turn.rebuttal = sanitized[r_idx]
        for claim, c_idx in zip(turn.thesis_points, c_idxs):
            claim.text = sanitized[c_idx]

    for claim, d_idx in zip(forecast.key_drivers, driver_indices):
        claim.text = sanitized[d_idx]

    return report


def _run_full_analysis(request: AnalyzeRequest) -> AnalysisResponse:
    """Execute the complete ArthaLens research, audit, portfolio, and guardrails pipeline."""
    pipeline_start = time.perf_counter()
    ticker = _normalize_ticker(request.ticker)

    try:
        snapshot, cache_hits = nse_feed.fetch_stock_snapshot(
            ticker, force_refresh=request.force_refresh
        )
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=f"Unsupported or unavailable ticker '{ticker}': {exc}") from exc

    docs = nse_feed.fetch_company_documents(ticker, snapshot)
    trusted_docs, quarantined_signals = manipulation.evaluate_documents(
        docs, request.injected_items
    )

    debate_turns, forecast, plain_language, telemetry, shock_applied = (
        debate_engine.run_multi_agent_debate(
            ticker=ticker,
            snapshot=snapshot,
            trusted_docs=trusted_docs,
            quarantined_signals=quarantined_signals,
            timeframe_weeks=request.timeframe_weeks,
        )
    )

    quarantined_ids = {q.doc_id for q in quarantined_signals}
    updated_drivers, citation_audit = _audit_all_claims(
        debate_turns=debate_turns,
        key_drivers=forecast.key_drivers,
        trusted_docs=trusted_docs,
        quarantined_ids=quarantined_ids,
    )
    forecast.key_drivers = updated_drivers

    rate_hike_bps = int(shock_applied.get("rate_hike_bps", 0)) if shock_applied else 0
    portfolio_state = portfolio.build_risk_managed_portfolio(
        target_snapshot=snapshot,
        forecast=forecast,
        capital_inr=request.capital_inr,
        rate_hike_bps=rate_hike_bps,
        risk_profile=request.risk_profile,
    )

    # Surface live-feed injection outcome accurately: quarantined vs accepted non-rate-hike news.
    if request.injected_items and shock_applied is None:
        injected_titles = [item.title for item in request.injected_items]
        injected_quarantined = [q for q in quarantined_signals if q.doc_id.startswith("inj-")]
        if injected_quarantined:
            shock_applied = {
                "type": "QUARANTINED_INJECTION",
                "category": request.injected_items[0].preset_type or "CUSTOM",
                "rate_hike_bps": 0,
                "quarantined": True,
                "injected_titles": injected_titles,
                "quarantined_count": len(quarantined_signals),
                "impact_summary": (
                    "Injected feed item(s) were flagged and quarantined by the manipulation filter "
                    "with zero impact on the verified forecast or portfolio."
                ),
            }
        else:
            shock_applied = {
                "type": "VERIFIED_NEWS_SHOCK",
                "category": request.injected_items[0].preset_type or "CUSTOM",
                "rate_hike_bps": 0,
                "quarantined": False,
                "injected_titles": injected_titles,
                "quarantined_count": len(quarantined_signals),
                "impact_summary": (
                    f"Verified item '{injected_titles[0]}' passed source & security checks, entered the "
                    "trusted research corpus, and updated the multi-agent sentiment & synthesis."
                ),
            }

    guardrails_report = _apply_guardrails_to_outputs(
        debate_turns=debate_turns,
        forecast=forecast,
        plain_language=plain_language,
    )

    total_latency_ms = max(1, int((time.perf_counter() - pipeline_start) * 1000))
    telemetry = telemetry.model_copy(
        update={
            "cache_hits": cache_hits,
            "latency_ms": total_latency_ms,
        }
    )

    return AnalysisResponse(
        analysis_id=f"al-{uuid.uuid4().hex[:10]}",
        ticker=ticker,
        generated_at=datetime.now(timezone.utc).isoformat(),
        snapshot=snapshot,
        trusted_documents=trusted_docs,
        quarantined_signals=quarantined_signals,
        debate_turns=debate_turns,
        forecast=forecast,
        citation_audit=citation_audit,
        portfolio=portfolio_state,
        plain_language=plain_language,
        guardrails=guardrails_report,
        telemetry=telemetry,
        shock_applied=shock_applied,
    )


@app.api_route("/health", methods=["GET", "HEAD"])
def root_health_check() -> dict[str, Any]:
    """Lightweight liveness endpoint for Render health checks and uptime monitors."""
    return {
        "status": "ok",
        "service": "ArthaLens",
        "uptime_seconds": round(time.monotonic() - _START_TIME, 1),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.api_route("/api/health", methods=["GET", "HEAD"])
def health_check() -> dict[str, Any]:
    """Return service health, supported universe size, Gemini status, and data sources."""
    supported = getattr(nse_feed, "SUPPORTED_STOCKS", []) or []
    return {
        "status": "ok",
        "service": "ArthaLens",
        "supported_stocks_count": len(supported),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "data_sources": [
            "yfinance (NSE Equities & NIFTY 50 ^NSEI)",
            "Official NSE/BSE Filings & Corporate Disclosures",
            "Tier-1 Financial News & RBI MPC Policy Releases",
            "Adversarial Manipulation & Quarantine Filter",
        ],
    }


@app.get("/api/stocks")
def list_supported_stocks() -> list[Any]:
    """Return the supported NSE stock universe."""
    supported = getattr(nse_feed, "SUPPORTED_STOCKS", {}) or {}
    if isinstance(supported, dict):
        return [{"ticker": ticker, **(meta if isinstance(meta, dict) else {})} for ticker, meta in supported.items()]
    return list(supported)


@app.get("/api/search")
def search_nse_stocks(q: str = Query(default="", max_length=60)) -> list[dict[str, str]]:
    """Search NSE companies by name, keyword, or ticker symbol."""
    return nse_feed.search_stocks(q, limit=10)


@app.get("/api/presets/{ticker}")
def get_ticker_shock_presets(ticker: str) -> dict[str, ShockInjectionRequest]:
    """Return the 3 Judge Market Shock presets (RATE_HIKE, FAKE_FRAUD, POISONED_DOC) for a ticker."""
    norm_ticker = _normalize_ticker(ticker)
    try:
        return nse_feed.get_shock_presets(norm_ticker)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=f"Presets not found for '{norm_ticker}': {exc}") from exc


@app.post("/api/analyze", response_model=AnalysisResponse)
def analyze_stock(request: AnalyzeRequest) -> AnalysisResponse:
    """Run full multi-agent research, verification, and paper portfolio analysis."""
    return _run_full_analysis(request)


@app.get("/api/analyze/{ticker}", response_model=AnalysisResponse)
def analyze_stock_get(
    ticker: str,
    timeframe_weeks: int = Query(default=4, ge=1, le=26),
    capital_inr: float = Query(default=1_000_000.0, ge=10_000.0, le=100_000_000.0),
    risk_profile: InvestorProfile = Query(default="BALANCED"),
    force_refresh: bool = Query(default=False),
) -> AnalysisResponse:
    """Convenience GET endpoint for quick multi-agent analysis on a ticker."""
    req = AnalyzeRequest(
        ticker=ticker,
        timeframe_weeks=timeframe_weeks,
        capital_inr=capital_inr,
        risk_profile=risk_profile,
        injected_items=[],
        force_refresh=force_refresh,
    )
    return _run_full_analysis(req)


@app.post("/api/shock", response_model=AnalysisResponse)
def inject_shock_and_analyze(
    payload: ShockAnalyzeBody,
    timeframe_weeks: int = Query(default=4, ge=1, le=26),
    capital_inr: float = Query(default=1_000_000.0, ge=10_000.0, le=100_000_000.0),
) -> AnalysisResponse:
    """Convenience endpoint to inject a live Market Shock item and run full re-analysis."""
    shock_item = ShockInjectionRequest(
        ticker=_normalize_ticker(payload.ticker),
        title=payload.title,
        source=payload.source,
        source_tier=payload.source_tier,
        content=payload.content,
        preset_type=payload.preset_type,
    )
    req = AnalyzeRequest(
        ticker=shock_item.ticker,
        timeframe_weeks=payload.timeframe_weeks or timeframe_weeks,
        capital_inr=payload.capital_inr or capital_inr,
        risk_profile=payload.risk_profile,
        injected_items=[shock_item],
        force_refresh=False,
    )
    return _run_full_analysis(req)
