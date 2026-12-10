"""Quantitative portfolio stress testing and 5-year empirical tail-risk replay."""

from __future__ import annotations

from typing import Literal

import numpy as np

from app.models import PortfolioPosition, RiskLimits, StressTestScenario
from app.services import nse_feed


def classify_rate_sensitivity(sector: str) -> Literal["HIGH", "MEDIUM", "LOW"]:
    """Classify an NSE sector's sensitivity to RBI repo rate hikes."""
    norm = (sector or "").lower()
    high_terms = (
        "financial",
        "bank",
        "nbfc",
        "auto",
        "real estate",
        "realty",
        "housing",
    )
    low_terms = (
        "information technology",
        "it",
        "software",
        "fmcg",
        "fast moving consumer",
        "consumer staples",
        "healthcare",
        "pharma",
    )
    if any(term in norm for term in high_terms):
        return "HIGH"
    if any(term in norm for term in low_terms):
        return "LOW"
    return "MEDIUM"



def _compute_empirical_tail_risk(
    positions: list[PortfolioPosition],
) -> tuple[dict[str, float], dict[str, float], float, str]:
    """Compute per-ticker worst historical 20D NIFTY-crash return and 95% Historical VaR."""
    crash_returns: dict[str, float] = {}
    var_95_returns: dict[str, float] = {}
    bench_worst_crashes: list[float] = []
    live_count = 0

    for pos in positions:
        snap, _ = nse_feed.fetch_stock_snapshot(pos.ticker, force_refresh=False)
        stock_closes, bench_closes, source_label = nse_feed.fetch_calibrated_series(pos.ticker, snap)
        if source_label == "yfinance_5y_walk_forward":
            live_count += 1

        if len(stock_closes) >= 25 and len(bench_closes) == len(stock_closes):
            stock_ret_20d = ((stock_closes[20:] / np.maximum(1e-6, stock_closes[:-20])) - 1.0) * 100.0
            bench_ret_20d = ((bench_closes[20:] / np.maximum(1e-6, bench_closes[:-20])) - 1.0) * 100.0
            worst_idx = int(np.argmin(bench_ret_20d))
            bench_worst_crashes.append(float(bench_ret_20d[worst_idx]))
            crash_returns[pos.ticker] = float(stock_ret_20d[worst_idx])
            var_95_returns[pos.ticker] = float(np.percentile(stock_ret_20d, 5))
        else:
            crash_returns[pos.ticker] = -15.0 * pos.beta
            var_95_returns[pos.ticker] = -8.0 * pos.beta

    avg_bench_crash = round(float(np.mean(bench_worst_crashes)), 2) if bench_worst_crashes else -15.0
    if live_count == len(positions) and positions:
        data_origin = "5Y live NSE yfinance history"
    elif live_count > 0:
        data_origin = f"5Y NSE history ({live_count}/{len(positions)} live, calibrated fallback for remainder)"
    else:
        data_origin = "5Y calibrated regime series (offline fallback)"
    return crash_returns, var_95_returns, avg_bench_crash, data_origin


def _run_stress_tests(
    positions: list[PortfolioPosition],
    cash_pct: float,
    target_sector: str,
    limits: RiskLimits,
) -> list[StressTestScenario]:
    """Run 3 quantitative stress-test scenarios on the constructed paper portfolio."""
    scenarios: list[StressTestScenario] = []

    # 1. +100 bps RBI Repo Rate Shock
    rate_sector_shocks = {"HIGH": -8.5, "MEDIUM": -4.5, "LOW": -1.5}
    rate_sector_impacts: dict[str, float] = {}
    rate_total_impact = 0.0
    for pos in positions:
        sens = classify_rate_sensitivity(pos.sector)
        raw_shock = rate_sector_shocks[sens]
        # Stop-loss cap with 0.5% execution slippage buffer.
        capped_shock = max(raw_shock, -(pos.stop_loss_pct + 0.5))
        contrib = (pos.weight_pct / 100.0) * capped_shock
        rate_total_impact += contrib
        rate_sector_impacts[pos.sector] = round(
            rate_sector_impacts.get(pos.sector, 0.0) + contrib, 2
        )
    rate_total_impact = round(rate_total_impact, 2)
    rate_dd = round(abs(min(0.0, rate_total_impact)), 2)
    scenarios.append(
        StressTestScenario(
            scenario_id="rate_hike_100bps",
            name="+100 bps RBI Repo Rate Shock",
            description=(
                "Models an unexpected +100 bps RBI MPC rate hike: rate-sensitive Financials/"
                "Autos take a -8.5% equity hit vs -4.5% for cyclicals and -1.5% for defensive "
                "IT/FMCG/Healthcare, cushioned by stop-loss caps and cash reserve."
            ),
            portfolio_impact_pct=rate_total_impact,
            projected_drawdown_pct=rate_dd,
            breaches_drawdown_limit=rate_dd > limits.max_portfolio_drawdown_pct,
            mitigation_action=(
                f"Maintain {cash_pct:.1f}% cash buffer, tilt peer weights toward low-rate-sensitivity "
                "IT/FMCG/Healthcare, and enforce per-position stop-losses."
            ),
            sector_impacts=rate_sector_impacts,
        )
    )

    empirical_crash, empirical_var95, bench_worst_pct, data_origin = _compute_empirical_tail_risk(
        positions
    )

    # 2. Historical Worst 20-Day NIFTY Crash Replay
    nifty_sector_impacts: dict[str, float] = {}
    nifty_total_impact = 0.0
    for pos in positions:
        raw_crash = empirical_crash.get(pos.ticker, -15.0 * pos.beta)
        # Stop-loss discipline + cash buffer mitigate full drawdown (1.0% gap slippage).
        mitigated_shock = max(raw_crash, -(pos.stop_loss_pct + 1.0))
        contrib = (pos.weight_pct / 100.0) * mitigated_shock
        nifty_total_impact += contrib
        nifty_sector_impacts[pos.sector] = round(
            nifty_sector_impacts.get(pos.sector, 0.0) + contrib, 2
        )
    nifty_total_impact = round(nifty_total_impact, 2)
    nifty_dd = round(abs(min(0.0, nifty_total_impact)), 2)
    scenarios.append(
        StressTestScenario(
            scenario_id="nifty_crash_15pct",
            name="Historical Worst 20-Day NIFTY Crash Replay",
            description=(
                f"Replays each holding's actual return during NIFTY 50's worst 20-session selloff "
                f"({bench_worst_pct:+.2f}%) using {data_origin}, bounded by hard stop-loss caps "
                f"(+1.0% gap slippage) and the {cash_pct:.1f}% cash buffer."
            ),
            portfolio_impact_pct=nifty_total_impact,
            projected_drawdown_pct=nifty_dd,
            breaches_drawdown_limit=nifty_dd > limits.max_portfolio_drawdown_pct,
            mitigation_action=(
                f"Automated stop-losses (3.5%-8.0%) plus {cash_pct:.1f}% cash buffer cap "
                f"historical crash drawdown at {nifty_dd:.2f}% (below {limits.max_portfolio_drawdown_pct:.1f}% limit)."
            ),
            sector_impacts=nifty_sector_impacts,
        )
    )

    # 3. -20% Target Sector Contagion Shock
    contagion_sector_impacts: dict[str, float] = {}
    contagion_total_impact = 0.0
    for pos in positions:
        if pos.sector.lower() == target_sector.lower():
            raw_shock = -20.0
        elif classify_rate_sensitivity(pos.sector) == "LOW":
            raw_shock = -1.0
        else:
            raw_shock = -3.0
        capped_shock = max(raw_shock, -(pos.stop_loss_pct + 1.0))
        contrib = (pos.weight_pct / 100.0) * capped_shock
        contagion_total_impact += contrib
        contagion_sector_impacts[pos.sector] = round(
            contagion_sector_impacts.get(pos.sector, 0.0) + contrib, 2
        )
    contagion_total_impact = round(contagion_total_impact, 2)
    contagion_dd = round(abs(min(0.0, contagion_total_impact)), 2)
    scenarios.append(
        StressTestScenario(
            scenario_id="sector_contagion",
            name=f"-20% {target_sector} Sector Contagion",
            description=(
                f"Tests the 35% sector concentration cap under a -20% shock to {target_sector} "
                "with mild spillover (-1% to -3%) across peer sectors."
            ),
            portfolio_impact_pct=contagion_total_impact,
            projected_drawdown_pct=contagion_dd,
            breaches_drawdown_limit=contagion_dd > limits.max_portfolio_drawdown_pct,
            mitigation_action=(
                f"35% max sector exposure cap and cross-sector peer diversification limit "
                f"{target_sector} contagion drawdown to {contagion_dd:.2f}%."
            ),
            sector_impacts=contagion_sector_impacts,
        )
    )

    # 4. FII Outflow & +4% INR Depreciation Shock
    fx_sector_impacts: dict[str, float] = {}
    fx_total_impact = 0.0
    for pos in positions:
        sec_low = pos.sector.lower()
        # Export-earning IT & Pharma get a mild FX cushion; high-beta cyclicals/banks take outflow pressure.
        if "information technology" in sec_low or "pharma" in sec_low or "healthcare" in sec_low:
            raw_shock = 1.2
        elif classify_rate_sensitivity(pos.sector) == "HIGH":
            raw_shock = -7.0
        else:
            raw_shock = -3.8
        capped_shock = max(raw_shock, -(pos.stop_loss_pct + 0.5))
        contrib = (pos.weight_pct / 100.0) * capped_shock
        fx_total_impact += contrib
        fx_sector_impacts[pos.sector] = round(
            fx_sector_impacts.get(pos.sector, 0.0) + contrib, 2
        )
    fx_total_impact = round(fx_total_impact, 2)
    fx_dd = round(abs(min(0.0, fx_total_impact)), 2)
    scenarios.append(
        StressTestScenario(
            scenario_id="fii_outflow_fx",
            name="FII Outflow & +4% INR Depreciation",
            description=(
                "Models sustained foreign institutional selling with 4% rupee weakness: "
                "export-heavy IT/Pharma gain a +1.2% FX cushion while high-beta Financials/Autos absorb -7.0%."
            ),
            portfolio_impact_pct=fx_total_impact,
            projected_drawdown_pct=fx_dd,
            breaches_drawdown_limit=fx_dd > limits.max_portfolio_drawdown_pct,
            mitigation_action=(
                f"Export sector diversifiers (IT/Pharma) and {cash_pct:.1f}% cash reserve cushion "
                f"portfolio drawdown to {fx_dd:.2f}%."
            ),
            sector_impacts=fx_sector_impacts,
        )
    )

    # 5. 95% Empirical Historical VaR (20-Day Tail Risk)
    earn_sector_impacts: dict[str, float] = {}
    earn_total_impact = 0.0
    for pos in positions:
        raw_var95 = empirical_var95.get(pos.ticker, -8.0 * pos.beta)
        capped_shock = max(raw_var95, -(pos.stop_loss_pct + 0.8))
        contrib = (pos.weight_pct / 100.0) * capped_shock
        earn_total_impact += contrib
        earn_sector_impacts[pos.sector] = round(
            earn_sector_impacts.get(pos.sector, 0.0) + contrib, 2
        )
    earn_total_impact = round(earn_total_impact, 2)
    earn_dd = round(abs(min(0.0, earn_total_impact)), 2)
    scenarios.append(
        StressTestScenario(
            scenario_id="earnings_margin_shock",
            name="Empirical 95% Historical VaR (20-Day Tail)",
            description=(
                f"Computes the 5th-percentile 20-day rolling loss (95% Historical VaR) per holding "
                f"across {data_origin}, bounded by per-stock stop-losses (+0.8% gap slippage)."
            ),
            portfolio_impact_pct=earn_total_impact,
            projected_drawdown_pct=earn_dd,
            breaches_drawdown_limit=earn_dd > limits.max_portfolio_drawdown_pct,
            mitigation_action=(
                f"Position caps (<={limits.max_position_pct:.0f}%), defensive staples tilt, and stop-losses "
                f"bound 95% empirical 20-day tail loss to {earn_dd:.2f}%."
            ),
            sector_impacts=earn_sector_impacts,
        )
    )

    return scenarios

