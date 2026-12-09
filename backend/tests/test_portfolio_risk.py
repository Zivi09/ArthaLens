"""Tests for Requirement 6: Paper portfolio position, sector, drawdown limits & stress tests."""

from __future__ import annotations

from app.services import debate_engine, manipulation, nse_feed, portfolio


def test_paper_portfolio_enforces_position_sector_cash_and_drawdown_limits():
    snap, _ = nse_feed.fetch_stock_snapshot("HDFCBANK.NS", force_refresh=False)
    docs = nse_feed.fetch_company_documents("HDFCBANK.NS", snap)
    trusted, quarantined = manipulation.evaluate_documents(docs, [])
    _, forecast, _, _, _ = debate_engine.run_multi_agent_debate(
        ticker="HDFCBANK.NS",
        snapshot=snap,
        trusted_docs=trusted,
        quarantined_signals=quarantined,
        timeframe_weeks=4,
    )

    state = portfolio.build_risk_managed_portfolio(
        target_snapshot=snap,
        forecast=forecast,
        capital_inr=1_000_000.0,
        rate_hike_bps=0,
    )

    assert state.paper_trading_only is True
    assert all(pos.paper_only is True for pos in state.positions)
    assert len(state.positions) >= 4
    assert state.cash_pct >= state.limits.min_cash_buffer_pct
    assert all(pos.weight_pct <= state.limits.max_position_pct for pos in state.positions)
    assert all(w <= state.limits.max_sector_pct for w in state.sector_exposures.values())
    assert all(check["passed"] is True for check in state.limit_checks)


def test_portfolio_stress_tests_cover_three_scenarios_and_rate_hike_de_risking():
    snap, _ = nse_feed.fetch_stock_snapshot("ICICIBANK.NS", force_refresh=False)
    docs = nse_feed.fetch_company_documents("ICICIBANK.NS", snap)
    trusted, quarantined = manipulation.evaluate_documents(docs, [])
    _, forecast, _, _, _ = debate_engine.run_multi_agent_debate(
        ticker="ICICIBANK.NS",
        snapshot=snap,
        trusted_docs=trusted,
        quarantined_signals=quarantined,
        timeframe_weeks=4,
    )

    base_port = portfolio.build_risk_managed_portfolio(snap, forecast, 1_000_000.0, rate_hike_bps=0)
    hike_port = portfolio.build_risk_managed_portfolio(snap, forecast, 1_000_000.0, rate_hike_bps=50)

    scenario_ids = {s.scenario_id for s in base_port.stress_tests}
    assert scenario_ids == {
        "rate_hike_100bps",
        "nifty_crash_15pct",
        "sector_contagion",
        "fii_outflow_fx",
        "earnings_margin_shock",
    }
    for sc in base_port.stress_tests:
        assert sc.portfolio_impact_pct <= 2.0
        assert sc.projected_drawdown_pct >= 0.0
        assert sc.mitigation_action

    by_id = {s.scenario_id: s for s in base_port.stress_tests}
    assert "Worst 20-Day NIFTY Crash Replay" in by_id["nifty_crash_15pct"].name
    assert "95% Historical VaR" in by_id["earnings_margin_shock"].name
    assert forecast.calibration is not None
    assert forecast.calibration.directional_hit_rate_pct is not None
    assert 0.0 <= forecast.calibration.directional_hit_rate_pct <= 100.0

    base_target_w = next(p.weight_pct for p in base_port.positions if p.ticker == "ICICIBANK.NS")
    hike_target_w = next(p.weight_pct for p in hike_port.positions if p.ticker == "ICICIBANK.NS")
    assert hike_target_w <= base_target_w
    assert hike_port.cash_pct >= base_port.cash_pct


def test_investor_risk_profiles_enforce_distinct_caps():
    snap, _ = market_data_snap()
    docs = nse_feed.fetch_company_documents("RELIANCE.NS", snap)
    trusted, quarantined = manipulation.evaluate_documents(docs, [])
    _, forecast, _, _, _ = debate_engine.run_multi_agent_debate(
        ticker="RELIANCE.NS",
        snapshot=snap,
        trusted_docs=trusted,
        quarantined_signals=quarantined,
        timeframe_weeks=4,
    )

    cautious = portfolio.build_risk_managed_portfolio(snap, forecast, 1_000_000.0, risk_profile="CAUTIOUS")
    adventurous = portfolio.build_risk_managed_portfolio(snap, forecast, 1_000_000.0, risk_profile="ADVENTUROUS")

    assert cautious.limits.max_position_pct == 12.0
    assert cautious.limits.min_cash_buffer_pct == 20.0
    assert cautious.cash_pct >= 20.0
    assert all(p.weight_pct <= 12.0 for p in cautious.positions)
    assert adventurous.limits.max_position_pct == 25.0
    assert adventurous.cash_pct < cautious.cash_pct


def market_data_snap():
    return nse_feed.fetch_stock_snapshot("RELIANCE.NS", force_refresh=False)
