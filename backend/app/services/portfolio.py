"""Risk-managed paper portfolio construction and quantitative stress testing."""

from __future__ import annotations

from typing import Any

from app.models import (
    Forecast,
    InvestorProfile,
    PortfolioPosition,
    PortfolioState,
    RiskLimits,
    StockSnapshot,
)
from app.services import nse_feed
from app.services.portfolio_stress import _run_stress_tests, classify_rate_sensitivity

PROFILE_LIMITS: dict[InvestorProfile, RiskLimits] = {
    "CAUTIOUS": RiskLimits(
        max_position_pct=12.0,
        max_sector_pct=25.0,
        max_portfolio_drawdown_pct=7.0,
        min_cash_buffer_pct=20.0,
    ),
    "BALANCED": RiskLimits(
        max_position_pct=20.0,
        max_sector_pct=35.0,
        max_portfolio_drawdown_pct=10.0,
        min_cash_buffer_pct=10.0,
    ),
    "ADVENTUROUS": RiskLimits(
        max_position_pct=25.0,
        max_sector_pct=40.0,
        max_portfolio_drawdown_pct=14.0,
        min_cash_buffer_pct=5.0,
    ),
}

_DEFAULT_PEER_METADATA: dict[str, dict[str, Any]] = {
    "TCS.NS": {
        "company_name": "Tata Consultancy Services Ltd",
        "sector": "Information Technology",
        "price": 3980.0,
        "beta": 0.78,
    },
    "INFY.NS": {
        "company_name": "Infosys Ltd",
        "sector": "Information Technology",
        "price": 1820.0,
        "beta": 0.85,
    },
    "HINDUNILVR.NS": {
        "company_name": "Hindustan Unilever Ltd",
        "sector": "Fast Moving Consumer Goods",
        "price": 2460.0,
        "beta": 0.65,
    },
    "ITC.NS": {
        "company_name": "ITC Ltd",
        "sector": "Fast Moving Consumer Goods",
        "price": 465.0,
        "beta": 0.72,
    },
    "SUNPHARMA.NS": {
        "company_name": "Sun Pharmaceutical Industries Ltd",
        "sector": "Healthcare",
        "price": 1760.0,
        "beta": 0.74,
    },
    "HDFCBANK.NS": {
        "company_name": "HDFC Bank Ltd",
        "sector": "Financial Services",
        "price": 1680.0,
        "beta": 1.08,
    },
    "ICICIBANK.NS": {
        "company_name": "ICICI Bank Ltd",
        "sector": "Financial Services",
        "price": 1245.0,
        "beta": 1.05,
    },
    "RELIANCE.NS": {
        "company_name": "Reliance Industries Ltd",
        "sector": "Energy",
        "price": 1285.0,
        "beta": 1.04,
    },
    "TATAMOTORS.NS": {
        "company_name": "Tata Motors Ltd",
        "sector": "Automobiles",
        "price": 865.0,
        "beta": 1.24,
    },
    "BHARTIARTL.NS": {
        "company_name": "Bharti Airtel Ltd",
        "sector": "Telecommunication",
        "price": 1590.0,
        "beta": 0.88,
    },
}


def _normalize_supported_stock(entry: Any) -> dict[str, str]:
    """Extract ticker, company_name, and sector from an entry in SUPPORTED_STOCKS."""
    if isinstance(entry, dict):
        ticker = str(entry.get("ticker", "")).strip()
        company_name = str(
            entry.get("company_name") or entry.get("name") or ticker
        ).strip()
        sector = str(entry.get("sector") or "Diversified").strip()
        return {"ticker": ticker, "company_name": company_name, "sector": sector}

    ticker = str(getattr(entry, "ticker", entry)).strip()
    company_name = str(
        getattr(entry, "company_name", getattr(entry, "name", ticker))
    ).strip()
    sector = str(getattr(entry, "sector", "Diversified")).strip()
    return {"ticker": ticker, "company_name": company_name, "sector": sector}


def _get_peer_candidates(
    target_snapshot: StockSnapshot,
    prefer_defensive: bool,
    max_peers: int = 4,
) -> list[dict[str, Any]]:
    """Select 3-4 diversified peer stocks across distinct sectors from SUPPORTED_STOCKS."""
    raw_supported = getattr(nse_feed, "SUPPORTED_STOCKS", {}) or {}
    if isinstance(raw_supported, dict):
        candidates = [
            _normalize_supported_stock({"ticker": ticker, **(meta if isinstance(meta, dict) else {})})
            for ticker, meta in raw_supported.items()
        ]
    else:
        candidates = [_normalize_supported_stock(item) for item in raw_supported]
    candidates = [
        c for c in candidates if c["ticker"] and c["ticker"] != target_snapshot.ticker
    ]

    if not candidates:
        candidates = [
            {
                "ticker": t,
                "company_name": meta["company_name"],
                "sector": meta["sector"],
            }
            for t, meta in _DEFAULT_PEER_METADATA.items()
            if t != target_snapshot.ticker
        ]

    sensitivity_rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
    if prefer_defensive:
        candidates.sort(
            key=lambda c: (
                c["sector"].lower() == target_snapshot.sector.lower(),
                sensitivity_rank[classify_rate_sensitivity(c["sector"])],
                c["ticker"],
            )
        )
    else:
        candidates.sort(
            key=lambda c: (
                c["sector"].lower() == target_snapshot.sector.lower(),
                sensitivity_rank[classify_rate_sensitivity(c["sector"])],
            )
        )

    selected: list[dict[str, Any]] = []
    used_sectors: set[str] = {target_snapshot.sector.lower()}

    # First pass: strictly pick peers from sectors distinct from target and from each other.
    for cand in candidates:
        sec_key = cand["sector"].lower()
        if sec_key not in used_sectors:
            selected.append(cand)
            used_sectors.add(sec_key)
        if len(selected) == max_peers:
            break

    # Second pass: top up to at least 3-4 peers if fewer distinct sectors exist.
    if len(selected) < max_peers:
        picked_tickers = {s["ticker"] for s in selected}
        for cand in candidates:
            if cand["ticker"] not in picked_tickers:
                selected.append(cand)
                picked_tickers.add(cand["ticker"])
            if len(selected) == max_peers:
                break

    enriched: list[dict[str, Any]] = []
    for cand in selected:
        ticker = cand["ticker"]
        fallback = _DEFAULT_PEER_METADATA.get(ticker, {})
        try:
            peer_snap, _ = nse_feed.fetch_stock_snapshot(ticker, force_refresh=False)
            enriched.append(
                {
                    "ticker": peer_snap.ticker,
                    "company_name": peer_snap.company_name,
                    "sector": peer_snap.sector,
                    "current_price": max(1.0, float(peer_snap.current_price)),
                    "beta": max(0.3, min(2.0, float(peer_snap.beta))),
                }
            )
        except Exception:
            enriched.append(
                {
                    "ticker": ticker,
                    "company_name": cand["company_name"]
                    or fallback.get("company_name", ticker),
                    "sector": cand["sector"] or fallback.get("sector", "Diversified"),
                    "current_price": float(fallback.get("price", 1500.0)),
                    "beta": float(fallback.get("beta", 0.90)),
                }
            )
    return enriched


def _compute_target_weight_and_cash(
    target_snapshot: StockSnapshot,
    forecast: Forecast,
    rate_hike_bps: int,
    limits: RiskLimits,
) -> tuple[float, float, float]:
    """Compute target stock weight (%), target cash buffer (%), and stop-loss (%)."""
    prob = float(forecast.probability)
    vol = float(target_snapshot.volatility_30d_ann)
    sensitivity = classify_rate_sensitivity(target_snapshot.sector)

    if forecast.direction == "OUTPERFORM":
        base_weight = 14.0 + max(0.0, prob - 0.50) * 36.0
        base_cash = 12.0
        stop_loss = min(8.0, max(5.0, vol * 0.26))
    elif forecast.direction == "NEUTRAL":
        base_weight = max(8.0, min(12.0, 9.5 + (prob - 0.50) * 10.0))
        base_cash = 15.0
        stop_loss = min(6.5, max(4.5, vol * 0.22))
    else:  # UNDERPERFORM
        base_weight = max(6.0, min(8.5, 8.0 - max(0.0, prob - 0.50) * 12.0))
        base_cash = 18.0
        stop_loss = min(5.0, max(3.5, vol * 0.18))

    # Scale down for elevated 30-day annualized volatility (> 25%).
    if vol > 25.0:
        base_weight -= min(4.0, (vol - 25.0) * 0.25)
        base_cash += min(4.0, (vol - 25.0) * 0.20)

    # Adjust for verified RBI repo rate hike shock based on sector rate sensitivity.
    if rate_hike_bps > 0:
        hike_units = rate_hike_bps / 100.0
        if sensitivity == "HIGH":
            base_weight -= hike_units * 4.0
            base_cash += hike_units * 4.0
        elif sensitivity == "MEDIUM":
            base_weight -= hike_units * 1.8
            base_cash += hike_units * 2.5
        else:
            if forecast.direction == "OUTPERFORM":
                base_weight += min(1.0, hike_units * 0.5)
            base_cash += hike_units * 1.5

    max_pos_cap = min(limits.max_position_pct - 0.5, 19.5)
    target_weight = round(max(6.0, min(max_pos_cap, base_weight)), 2)
    target_cash = round(
        max(limits.min_cash_buffer_pct + 1.0, min(30.0, base_cash)), 2
    )
    return target_weight, target_cash, round(stop_loss, 2)


def _allocate_peer_weights(
    peers: list[dict[str, Any]],
    remaining_equity_pct: float,
    target_sector: str,
    target_weight_pct: float,
    limits: RiskLimits,
) -> dict[str, float]:
    """Distribute remaining equity budget across peers while respecting position & sector caps."""
    if not peers or remaining_equity_pct <= 0:
        return {p["ticker"]: 0.0 for p in peers}

    sensitivity_penalty = {"LOW": 0.0, "MEDIUM": 0.15, "HIGH": 0.35}
    raw_scores: dict[str, float] = {}
    for peer in peers:
        sens = classify_rate_sensitivity(peer["sector"])
        risk_factor = 0.65 * peer["beta"] + 0.35 * (1.0 + sensitivity_penalty[sens])
        raw_scores[peer["ticker"]] = 1.0 / max(0.4, risk_factor)

    total_score = sum(raw_scores.values())
    max_pos_cap = min(limits.max_position_pct - 0.5, 19.5)
    max_sec_cap = min(limits.max_sector_pct - 0.5, 34.5)

    weights: dict[str, float] = {p["ticker"]: 0.0 for p in peers}
    sector_used: dict[str, float] = {target_sector: target_weight_pct}

    # Two-pass capped water-filling so unused capacity redistributes without exceeding caps.
    unallocated = remaining_equity_pct
    for _ in range(3):
        if unallocated <= 0.05:
            break
        eligible = [
            p
            for p in peers
            if weights[p["ticker"]] < max_pos_cap - 0.05
            and sector_used.get(p["sector"], 0.0) < max_sec_cap - 0.05
        ]
        if not eligible:
            break
        elig_score = sum(raw_scores[p["ticker"]] for p in eligible)
        distributed = 0.0
        for p in eligible:
            ticker = p["ticker"]
            sector = p["sector"]
            desired_add = unallocated * (raw_scores[ticker] / elig_score)
            pos_room = max_pos_cap - weights[ticker]
            sec_room = max_sec_cap - sector_used.get(sector, 0.0)
            allowed_add = max(0.0, min(desired_add, pos_room, sec_room))
            weights[ticker] = round(weights[ticker] + allowed_add, 2)
            sector_used[sector] = sector_used.get(sector, 0.0) + allowed_add
            distributed += allowed_add
        if distributed <= 0.01:
            break
        unallocated -= distributed

    return weights


def build_risk_managed_portfolio(
    target_snapshot: StockSnapshot,
    forecast: Forecast,
    capital_inr: float = 1_000_000.0,
    rate_hike_bps: int = 0,
    risk_profile: InvestorProfile = "BALANCED",
) -> PortfolioState:
    """Build a diversified 4-to-5 stock paper portfolio enforcing profile RiskLimits."""
    limits = PROFILE_LIMITS.get(risk_profile, PROFILE_LIMITS["BALANCED"])
    prefer_defensive = rate_hike_bps > 0 or forecast.direction != "OUTPERFORM" or risk_profile == "CAUTIOUS"

    target_weight_pct, target_cash_pct, target_stop_loss = _compute_target_weight_and_cash(
        target_snapshot=target_snapshot,
        forecast=forecast,
        rate_hike_bps=rate_hike_bps,
        limits=limits,
    )

    peers = _get_peer_candidates(
        target_snapshot=target_snapshot,
        prefer_defensive=prefer_defensive,
        max_peers=4,
    )
    remaining_equity_pct = max(0.0, 100.0 - target_cash_pct - target_weight_pct)
    peer_weights = _allocate_peer_weights(
        peers=peers,
        remaining_equity_pct=remaining_equity_pct,
        target_sector=target_snapshot.sector,
        target_weight_pct=target_weight_pct,
        limits=limits,
    )

    positions: list[PortfolioPosition] = []

    # Build target position first.
    target_price = max(1.0, float(target_snapshot.current_price))
    target_alloc_budget = capital_inr * (target_weight_pct / 100.0)
    target_shares = int(target_alloc_budget // target_price)
    if target_shares == 0 and target_price <= capital_inr * (limits.max_position_pct / 100.0) * 0.95:
        target_shares = 1
    target_alloc_inr = round(target_shares * target_price, 2)
    target_actual_pct = round((target_alloc_inr / capital_inr) * 100.0, 2)

    target_rationale = (
        f"Primary thesis ({forecast.direction}, {round(forecast.probability * 100)}% prob): "
        f"sized at {target_actual_pct:.1f}% with {target_stop_loss:.1f}% stop-loss"
        + (f" (rate-shock adjusted +{rate_hike_bps} bps)." if rate_hike_bps > 0 else ".")
    )
    positions.append(
        PortfolioPosition(
            ticker=target_snapshot.ticker,
            company_name=target_snapshot.company_name,
            sector=target_snapshot.sector,
            weight_pct=target_actual_pct,
            allocated_inr=target_alloc_inr,
            shares=target_shares,
            entry_price=round(target_price, 2),
            current_price=round(target_price, 2),
            beta=round(float(target_snapshot.beta), 2),
            stop_loss_pct=target_stop_loss,
            rationale=target_rationale,
            paper_only=True,
        )
    )

    # Build diversified peer positions.
    for peer in peers:
        w_pct = peer_weights.get(peer["ticker"], 0.0)
        if w_pct <= 0.0:
            continue
        price = max(1.0, float(peer["current_price"]))
        beta = float(peer["beta"])
        budget = capital_inr * (w_pct / 100.0)
        shares = int(budget // price)
        if shares == 0:
            continue
        alloc_inr = round(shares * price, 2)
        actual_pct = round((alloc_inr / capital_inr) * 100.0, 2)
        stop_loss = round(min(8.0, max(5.0, 5.5 + (beta - 0.8) * 2.5)), 2)
        sens = classify_rate_sensitivity(peer["sector"])
        positions.append(
            PortfolioPosition(
                ticker=peer["ticker"],
                company_name=peer["company_name"],
                sector=peer["sector"],
                weight_pct=actual_pct,
                allocated_inr=alloc_inr,
                shares=shares,
                entry_price=round(price, 2),
                current_price=round(price, 2),
                beta=round(beta, 2),
                stop_loss_pct=stop_loss,
                rationale=(
                    f"Cross-sector diversifier ({peer['sector']}, {sens} rate sensitivity, "
                    f"beta {beta:.2f}) stabilizing portfolio variance."
                ),
                paper_only=True,
            )
        )

    total_invested_inr = round(sum(p.allocated_inr for p in positions), 2)
    cash_inr = round(max(0.0, capital_inr - total_invested_inr), 2)
    cash_pct = round((cash_inr / capital_inr) * 100.0, 2)

    sector_exposures: dict[str, float] = {}
    for pos in positions:
        sector_exposures[pos.sector] = round(
            sector_exposures.get(pos.sector, 0.0) + pos.weight_pct, 2
        )

    stress_tests = _run_stress_tests(
        positions=positions,
        cash_pct=cash_pct,
        target_sector=target_snapshot.sector,
        limits=limits,
    )

    max_pos_actual = round(max((p.weight_pct for p in positions), default=0.0), 2)
    max_sector_actual = round(max(sector_exposures.values(), default=0.0), 2)
    max_stress_dd = round(max((s.projected_drawdown_pct for s in stress_tests), default=0.0), 2)

    limit_checks: list[dict[str, Any]] = [
        {
            "rule": "Max Single Position Weight",
            "limit": f"<= {limits.max_position_pct:.1f}%",
            "limit_value": limits.max_position_pct,
            "actual_value": max_pos_actual,
            "unit": "%",
            "passed": max_pos_actual <= limits.max_position_pct,
            "detail": f"Largest single stock weight is {max_pos_actual:.2f}% (limit {limits.max_position_pct:.1f}%).",
        },
        {
            "rule": "Max Single Sector Exposure",
            "limit": f"<= {limits.max_sector_pct:.1f}%",
            "limit_value": limits.max_sector_pct,
            "actual_value": max_sector_actual,
            "unit": "%",
            "passed": max_sector_actual <= limits.max_sector_pct,
            "detail": f"Largest sector exposure is {max_sector_actual:.2f}% (limit {limits.max_sector_pct:.1f}%).",
        },
        {
            "rule": "Minimum Cash Buffer",
            "limit": f">= {limits.min_cash_buffer_pct:.1f}%",
            "limit_value": limits.min_cash_buffer_pct,
            "actual_value": cash_pct,
            "unit": "%",
            "passed": cash_pct >= limits.min_cash_buffer_pct,
            "detail": f"Cash reserve held at {cash_pct:.2f}% (INR {cash_inr:,.0f}; min {limits.min_cash_buffer_pct:.1f}%).",
        },
        {
            "rule": "Max Stress-Test Portfolio Drawdown",
            "limit": f"<= {limits.max_portfolio_drawdown_pct:.1f}%",
            "limit_value": limits.max_portfolio_drawdown_pct,
            "actual_value": max_stress_dd,
            "unit": "%",
            "passed": max_stress_dd <= limits.max_portfolio_drawdown_pct,
            "detail": f"Worst-case stress drawdown is {max_stress_dd:.2f}% (limit {limits.max_portfolio_drawdown_pct:.1f}%).",
        },
    ]

    return PortfolioState(
        risk_profile=risk_profile,
        total_capital_inr=round(capital_inr, 2),
        cash_inr=cash_inr,
        cash_pct=cash_pct,
        positions=positions,
        sector_exposures=sector_exposures,
        limits=limits,
        limit_checks=limit_checks,
        stress_tests=stress_tests,
        paper_trading_only=True,
    )
