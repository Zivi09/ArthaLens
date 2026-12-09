"""Tests for Requirements 2 & 3: Multi-agent debate (3+ agents + Judge) and committed forecast."""

from __future__ import annotations

from app.services import debate_engine, manipulation, nse_feed


def test_multi_agent_debate_has_distinct_views_and_judge():
    snap, _ = nse_feed.fetch_stock_snapshot("INFY.NS", force_refresh=False)
    docs = nse_feed.fetch_company_documents("INFY.NS", snap)
    trusted_docs, quarantined = manipulation.evaluate_documents(docs, [])

    turns, forecast, plain, telemetry, shock = debate_engine.run_multi_agent_debate(
        ticker="INFY.NS",
        snapshot=snap,
        trusted_docs=trusted_docs,
        quarantined_signals=quarantined,
        timeframe_weeks=4,
    )

    # At least 3 distinct views + 1 Judge agent
    assert len(turns) >= 4
    stances = {t.stance for t in turns}
    assert "BULLISH" in stances
    assert "BEARISH" in stances
    assert "JUDGE_SYNTHESIS" in stances
    assert turns[-1].stance == "JUDGE_SYNTHESIS"

    # Every agent provides thesis points and a rebuttal
    for turn in turns:
        assert len(turn.thesis_points) >= 1
        assert turn.rebuttal.strip()
        assert 0.0 <= turn.confidence <= 1.0


def test_committed_forecast_has_direction_probability_and_timeframe():
    snap, _ = nse_feed.fetch_stock_snapshot("RELIANCE.NS", force_refresh=False)
    docs = nse_feed.fetch_company_documents("RELIANCE.NS", snap)
    trusted_docs, quarantined = manipulation.evaluate_documents(docs, [])

    _, forecast, _, _, _ = debate_engine.run_multi_agent_debate(
        ticker="RELIANCE.NS",
        snapshot=snap,
        trusted_docs=trusted_docs,
        quarantined_signals=quarantined,
        timeframe_weeks=6,
    )

    assert forecast.direction in {"OUTPERFORM", "UNDERPERFORM", "NEUTRAL"}
    assert 0.0 < forecast.probability < 1.0
    assert forecast.timeframe_weeks == 6
    assert forecast.benchmark == "NIFTY 50 (^NSEI)"
    assert forecast.headline
    assert forecast.bull_case_return_pct >= forecast.base_case_return_pct >= forecast.bear_case_return_pct
    assert len(forecast.key_drivers) >= 1
    assert len(forecast.invalidation_triggers) >= 1
