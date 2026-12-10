"""Multi-agent equity research debate engine with grounded citations and Gemini synthesis."""

from __future__ import annotations

import time
from typing import Any, Optional

from app.models import (
    AgentTurn,
    CalibrationMetrics,
    CitedClaim,
    CostTelemetry,
    DocumentRecord,
    Forecast,
    PlainLanguageSummary,
    QuarantinedSignal,
    SourceTier,
    StockSnapshot,
)
from app.services import calibration, citations, nse_feed
from app.services.debate_helpers import (
    _build_deterministic_hindi_summary,
    _build_verified_claim,
    _calibrate_forecast_math,
    _clamp,
    _detect_verified_rate_hike,
    _ensure_indexed_docs,
    _pick_grounded_citation,
    _score_doc_sentiment,
    _try_gemini_enrichment,
)
from app.services.portfolio import classify_rate_sensitivity


def run_multi_agent_debate(
    ticker: str,
    snapshot: StockSnapshot,
    trusted_docs: list[DocumentRecord],
    quarantined_signals: list[QuarantinedSignal],
    timeframe_weeks: int = 4,
) -> tuple[
    list[AgentTurn],
    Forecast,
    PlainLanguageSummary,
    CostTelemetry,
    Optional[dict[str, Any]],
]:
    """Run the 5-agent grounded research debate, shock calibration, and plain-language synthesis."""
    start_ts = time.perf_counter()
    quarantined_ids = {q.doc_id for q in quarantined_signals}
    verified_docs = _ensure_indexed_docs(trusted_docs, quarantined_ids)
    used_passages: set[tuple[str, str]] = set()

    rate_hike_bps, rate_hike_docs = _detect_verified_rate_hike(verified_docs)
    s_series, b_series, cal_source = nse_feed.fetch_calibrated_series(ticker, snapshot)
    wf_result = calibration.run_walk_forward_calibration(
        stock_closes=s_series,
        benchmark_closes=b_series,
        horizon_sessions=20,
        source_label=cal_source,
    )
    cal = _calibrate_forecast_math(
        snapshot=snapshot,
        verified_docs=verified_docs,
        timeframe_weeks=timeframe_weeks,
        rate_hike_bps=rate_hike_bps,
        walk_forward=wf_result,
    )

    rel_1m = snapshot.change_pct_1m - snapshot.benchmark_change_1m
    pe_str = f"{snapshot.pe_ratio}x" if snapshot.pe_ratio is not None else "N/A"
    sensitivity = cal["sensitivity"]

    # --- 1. Bull Growth Analyst ---
    bull_claims: list[CitedClaim] = []
    c_bull_1 = _build_verified_claim(
        claim_id="bull-1",
        text=(
            f"{snapshot.company_name} posted {snapshot.change_pct_1m:+.2f}% 1M price performance "
            f"({rel_1m:+.2f}% vs NIFTY 50) supported by core business and earnings catalysts."
        ),
        verified_docs=verified_docs,
        trusted_docs=trusted_docs,
        quarantined_ids=quarantined_ids,
        query_terms=["growth", "revenue", "earnings", "expansion", "margin", "market share", snapshot.company_name],
        used_passages=used_passages,
        prefer_tiers=(SourceTier.OFFICIAL_FILING, SourceTier.MARKET_DATA, SourceTier.TIER1_NEWS),
    )
    if c_bull_1:
        bull_claims.append(c_bull_1)

    c_bull_2 = _build_verified_claim(
        claim_id="bull-2",
        text=(
            f"3M trend ({snapshot.change_pct_3m:+.2f}%) and balance-sheet scale reinforce "
            "operating resilience over the medium term."
        ),
        verified_docs=verified_docs,
        trusted_docs=trusted_docs,
        quarantined_ids=quarantined_ids,
        query_terms=["cash flow", "dividend", "order", "capex", "digital", "demand", "profit"],
        used_passages=used_passages,
        prefer_tiers=(SourceTier.TIER1_NEWS, SourceTier.OFFICIAL_FILING, SourceTier.MARKET_DATA),
    )
    if c_bull_2:
        bull_claims.append(c_bull_2)

    bull_conf = round(
        _clamp(cal["adjusted_outperform_prob"] + 0.08, 0.45, 0.78), 2
    )
    bull_turn = AgentTurn(
        agent_name="Bull Growth Analyst",
        role="Upside Catalysts & Earnings Momentum",
        stance="BULLISH",
        confidence=bull_conf,
        thesis_points=bull_claims,
        rebuttal=(
            f"Verified operating disclosures and {snapshot.change_pct_3m:+.2f}% 3M momentum support "
            "selective upside relative to NIFTY 50, provided execution margins hold."
        ),
        rejected_claims_count=0,
    )

    # --- 2. Bear Risk Skeptic ---
    bear_claims: list[CitedClaim] = []
    c_bear_1 = _build_verified_claim(
        claim_id="bear-1",
        text=(
            f"Valuation ({pe_str} P/E) and {snapshot.volatility_30d_ann:.2f}% annualized volatility "
            "leave limited room for earnings disappointment or margin compression."
        ),
        verified_docs=verified_docs,
        trusted_docs=trusted_docs,
        quarantined_ids=quarantined_ids,
        query_terms=["risk", "headwind", "competition", "margin", "valuation", "slowdown", "volatility"],
        used_passages=used_passages,
        prefer_tiers=(SourceTier.TIER1_NEWS, SourceTier.MARKET_DATA, SourceTier.OFFICIAL_FILING),
    )
    if c_bear_1:
        bear_claims.append(c_bear_1)

    c_bear_2 = _build_verified_claim(
        claim_id="bear-2",
        text=(
            f"With beta at {snapshot.beta:.2f}, macro tightening or global risk-off flows can "
            "trigger sharper pullbacks against the NIFTY 50 benchmark."
        ),
        verified_docs=verified_docs,
        trusted_docs=trusted_docs,
        quarantined_ids=quarantined_ids,
        query_terms=["cost", "inflation", "currency", "rate", "debt", "pressure", "decline"],
        used_passages=used_passages,
        prefer_tiers=(SourceTier.MARKET_DATA, SourceTier.TIER1_NEWS, SourceTier.OFFICIAL_FILING),
    )
    if c_bear_2:
        bear_claims.append(c_bear_2)

    bear_conf = round(
        _clamp(1.0 - cal["adjusted_outperform_prob"] + (0.10 if rate_hike_bps > 0 else 0.06), 0.44, 0.78),
        2,
    )
    bear_turn = AgentTurn(
        agent_name="Bear Risk Skeptic",
        role="Valuation, Margin & Downside Risks",
        stance="BEARISH",
        confidence=bear_conf,
        thesis_points=bear_claims,
        rebuttal=(
            f"Bull assumptions understate valuation sensitivity ({pe_str} P/E) and "
            f"downside beta ({snapshot.beta:.2f}) if sector demand softens or rates stay restrictive."
        ),
        rejected_claims_count=0,
    )

    # --- 3. Macro & Valuation Analyst ---
    macro_claims: list[CitedClaim] = []
    macro_query = (
        ["repo rate", "rate hike", "rate cut", "rbi", "mpc", "bps", "tightening"]
        if rate_hike_bps != 0
        else ["rbi", "macro", "sector", "valuation", "nifty", "benchmark", "inflation"]
    )
    rate_doc_nums = citations.extract_numeric_tokens(
        " ".join(d.content for d in rate_hike_docs)
    )
    bps_literal_in_doc = rate_hike_bps != 0 and f"{abs(rate_hike_bps):g}" in rate_doc_nums
    if rate_hike_bps > 0:
        macro_claim_text = (
            f"Verified RBI +{rate_hike_bps} bps rate hike alters discount rates and credit spreads "
            f"for {snapshot.sector} ({sensitivity} rate sensitivity)."
            if bps_literal_in_doc
            else f"Verified RBI repo rate hike alters discount rates and credit spreads for {snapshot.sector} ({sensitivity} rate sensitivity)."
        )
    elif rate_hike_bps < 0:
        macro_claim_text = (
            f"Verified RBI {rate_hike_bps} bps rate cut eases funding costs and valuation multiples "
            f"for {snapshot.sector} ({sensitivity} rate sensitivity)."
            if bps_literal_in_doc
            else f"Verified RBI repo rate cut eases funding costs and valuation multiples for {snapshot.sector} ({sensitivity} rate sensitivity)."
        )
    else:
        macro_claim_text = (
            f"{snapshot.sector} carries {sensitivity} rate sensitivity against current RBI policy and {pe_str} P/E valuation."
        )

    c_macro_1 = _build_verified_claim(
        claim_id="macro-1",
        text=macro_claim_text,
        verified_docs=rate_hike_docs if rate_hike_docs else verified_docs,
        trusted_docs=trusted_docs,
        quarantined_ids=quarantined_ids,
        query_terms=macro_query,
        used_passages=used_passages,
    )
    if c_macro_1:
        macro_claims.append(c_macro_1)

    macro_stance = (
        "BULLISH"
        if rate_hike_bps < 0 and sensitivity in {"HIGH", "MEDIUM"}
        else (
            "CAUTIOUS"
            if (rate_hike_bps > 0 or snapshot.volatility_30d_ann > 26.0 or (snapshot.pe_ratio or 0) > 35.0)
            else "NEUTRAL"
        )
    )
    macro_turn = AgentTurn(
        agent_name="Macro & Valuation Analyst",
        role="RBI Policy, Sector Cycle & Relative Valuation",
        stance=macro_stance,
        confidence=0.66 if rate_hike_bps != 0 else 0.58,
        thesis_points=macro_claims,
        rebuttal=(
            f"At {pe_str} P/E and {sensitivity} rate sensitivity, position sizing must account for "
            + (
                f"the verified {rate_hike_bps:+d} bps RBI repo rate decision."
                if rate_hike_bps != 0
                else "NIFTY 50 macro dispersion and 30D realized volatility."
            )
        ),
        rejected_claims_count=0,
    )

    # --- 4. Forensic Manipulation Auditor ---
    forensic_claims: list[CitedClaim] = []
    c_for_1 = _build_verified_claim(
        claim_id="forensic-1",
        text=(
            "Corroboration audit checked trusted exchange filings and tier-1 disclosures, "
            "isolating unverified or adversarial feed signals before debate synthesis."
        ),
        verified_docs=verified_docs,
        trusted_docs=trusted_docs,
        quarantined_ids=quarantined_ids,
        query_terms=["filing", "exchange", "nse", "quarter", "results", snapshot.ticker],
        used_passages=used_passages,
        prefer_tiers=(SourceTier.OFFICIAL_FILING, SourceTier.MARKET_DATA, SourceTier.TIER1_NEWS),
    )
    if c_for_1:
        forensic_claims.append(c_for_1)

    if quarantined_signals:
        flagged_summary = ", ".join(
            sorted({flag.value for q in quarantined_signals for flag in q.flag_types})
        )
        forensic_rebuttal = (
            f"SECURITY ENFORCED: Blocked {len(quarantined_signals)} feed item(s) flagged for "
            f"[{flagged_summary}]. Zero quarantined claims or injected instructions were allowed "
            "to influence the debate or final forecast."
        )
    else:
        forensic_rebuttal = (
            "All ingested documents passed source-tier and corroboration checks with zero "
            "manipulation or prompt-injection signals active in the research thesis."
        )

    forensic_turn = AgentTurn(
        agent_name="Forensic Manipulation Auditor",
        role="Source Integrity & Rumour Quarantine",
        stance="CAUTIOUS",
        confidence=0.92,
        thesis_points=forensic_claims,
        rebuttal=forensic_rebuttal,
        rejected_claims_count=len(quarantined_signals),
    )

    # --- Shock Delta Note & Shock Applied Metadata ---
    shock_delta_note: Optional[str] = None
    shock_applied: Optional[dict[str, Any]] = None
    if rate_hike_bps != 0:
        base_pct = round(cal["base_outperform_prob"] * 100)
        adj_pct = round(cal["adjusted_outperform_prob"] * 100)
        is_hike = rate_hike_bps > 0
        if is_hike:
            if sensitivity == "HIGH":
                effect_desc = "compresses net interest/demand outlook and lowers relative outperform odds"
            elif sensitivity == "MEDIUM":
                effect_desc = "raises funding/capex hurdles and trims relative outperform odds"
            else:
                effect_desc = "highlights defensive cash-flow resilience and relative sector rotation"
        else:
            if sensitivity == "HIGH":
                effect_desc = "lowers borrowing costs and lifts relative outperform odds for rate-sensitive demand"
            elif sensitivity == "MEDIUM":
                effect_desc = "eases financing hurdles and mildly supports relative outperform odds"
            else:
                effect_desc = "rotates flows modestly toward cyclicals over defensive cash-rich names"

        shock_delta_note = (
            f"Verified {rate_hike_bps:+d} bps RBI Repo Rate shock detected for {snapshot.sector} "
            f"({sensitivity} sensitivity): {effect_desc}. Outperform probability shifted from "
            f"{base_pct}% ({cal['base_direction']}) to {adj_pct}% (final call: {cal['final_direction']} "
            f"at {round(cal['final_probability'] * 100)}%)."
        )
        shock_applied = {
            "type": "VERIFIED_MACRO_SHOCK",
            "category": "RATE_HIKE" if is_hike else "RATE_CUT",
            "rate_hike_bps": rate_hike_bps,
            "sector_rate_sensitivity": sensitivity,
            "baseline_direction": cal["base_direction"],
            "baseline_probability": cal["base_probability"],
            "adjusted_direction": cal["final_direction"],
            "adjusted_probability": cal["final_probability"],
            "source_doc_ids": [d.doc_id for d in rate_hike_docs],
            "impact_summary": shock_delta_note,
        }

    # --- 5. Chief Investment Judge ---
    key_drivers: list[CitedClaim] = []
    for candidate_list in (
        macro_claims if rate_hike_bps != 0 else [],
        bull_claims,
        bear_claims,
        forensic_claims,
    ):
        for cl in candidate_list:
            if cl.verification_status == "VERIFIED" and len(key_drivers) < 3:
                # Re-verify under judge driver ID to keep claim IDs distinct.
                driver_claim = cl.model_copy(update={"claim_id": f"driver-{len(key_drivers) + 1}"})
                key_drivers.append(driver_claim)

    final_dir = cal["final_direction"]
    final_prob = cal["final_probability"]
    default_headline = (
        f"{snapshot.company_name} ({snapshot.ticker}): {round(final_prob * 100)}% probabilistic "
        f"{final_dir} call vs NIFTY 50 over {timeframe_weeks} weeks"
    )
    default_judge_rebuttal = (
        f"Synthesizing Bull ({bull_conf:.0%} conf), Bear ({bear_conf:.0%} conf), Macro ({macro_stance}), "
        f"and Forensic Auditor ({len(quarantined_signals)} quarantined): the Judge commits to a "
        f"{final_dir} view at {round(final_prob * 100)}% probability over {timeframe_weeks} weeks "
        f"(expected relative return {cal['expected_rel_ret']:+.2f}% vs ^NSEI). "
        + (shock_delta_note or "Thesis rests strictly on verified exchange filings and tier-1 disclosures.")
    )

    default_tldr_en = (
        f"Over the next {timeframe_weeks} weeks, our research agents estimate a {round(final_prob * 100)}% "
        f"probability that {snapshot.company_name} will {final_dir.lower()} the NIFTY 50 index "
        f"(expected relative move ~{cal['expected_rel_ret']:+.1f}%, range {cal['bear_case_ret']:+.1f}% "
        f"to {cal['bull_case_ret']:+.1f}%). "
        + (f"{shock_delta_note} " if shock_delta_note else "")
        + (
            f"Our safety filter blocked {len(quarantined_signals)} unverified rumour/injection item(s) "
            "so they did not affect this view. "
            if quarantined_signals
            else ""
        )
        + "This is an educational paper-trading simulation with strict 20% position limits and stop-losses."
    )
    default_tldr_hi = _build_deterministic_hindi_summary(
        snapshot=snapshot,
        direction=final_dir,
        probability=final_prob,
        timeframe_weeks=timeframe_weeks,
        quarantined_count=len(quarantined_signals),
        rate_hike_bps=rate_hike_bps,
    )

    allowed_numbers = citations.extract_numeric_tokens(
        " ".join(
            [
                default_headline,
                default_judge_rebuttal,
                default_tldr_en,
                default_tldr_hi,
                f"{snapshot.current_price:.2f} {snapshot.change_pct_1m:.2f} {snapshot.benchmark_change_1m:.2f} "
                f"{snapshot.volatility_30d_ann:.1f} {snapshot.beta:.2f} {snapshot.pe_ratio or ''}",
                *[d.content for d in verified_docs],
            ]
        )
    )

    gemini_payload, in_tok, out_tok, gemini_model_used = _try_gemini_enrichment(
        snapshot=snapshot,
        verified_docs=verified_docs,
        quarantined_signals=quarantined_signals,
        direction=final_dir,
        probability=final_prob,
        timeframe_weeks=timeframe_weeks,
        rate_hike_bps=rate_hike_bps,
        shock_delta_note=shock_delta_note,
        allowed_numbers=allowed_numbers,
    )

    if gemini_payload:
        headline = gemini_payload["headline"] or default_headline
        judge_rebuttal = gemini_payload["judge_rebuttal"] or default_judge_rebuttal
        tldr_english = gemini_payload["tldr_english"] or default_tldr_en
        hindi_candidate = gemini_payload["tldr_hindi"]
        tldr_hindi = (
            hindi_candidate
            if hindi_candidate and _DEVANAGARI_RE.search(hindi_candidate)
            else default_tldr_hi
        )
        llm_provider = "google-genai"
        model_used = gemini_model_used or "gemini-2.5-flash"
        cost_inr = round(((in_tok * 0.15 + out_tok * 0.60) / 1_000_000.0) * 85.0, 4)
    else:
        headline = default_headline
        judge_rebuttal = default_judge_rebuttal
        tldr_english = default_tldr_en
        tldr_hindi = default_tldr_hi
        llm_provider = "deterministic-grounded-fallback"
        model_used = "arthalens-quant-v1"
        in_tok = max(120, sum(len(d.content) for d in verified_docs) // 4)
        out_tok = (len(judge_rebuttal) + len(tldr_english) + len(tldr_hindi)) // 4
        cost_inr = 0.0

    judge_turn = AgentTurn(
        agent_name="Chief Investment Judge",
        role="Evidence Synthesis & Calibrated Forecast",
        stance="JUDGE_SYNTHESIS",
        confidence=final_prob,
        thesis_points=key_drivers,
        rebuttal=judge_rebuttal,
        rejected_claims_count=len(quarantined_signals),
    )

    debate_turns = [bull_turn, bear_turn, macro_turn, forensic_turn, judge_turn]

    invalidation_triggers = [
        f"Quarterly operating margin or earnings guidance miss > 150 bps vs consensus for {snapshot.ticker}.",
        f"Surprise RBI monetary policy shift affecting {snapshot.sector} ({sensitivity} rate sensitivity).",
        f"Sustained NIFTY 50 drawdown > 8% or 30D realized volatility spiking above {max(35.0, snapshot.volatility_30d_ann + 8.0):.0f}%.",
    ]

    cal_metrics = (
        CalibrationMetrics(
            ml_outperform_prob=wf_result.ml_outperform_prob,
            holdout_brier=wf_result.holdout_brier,
            baseline_brier=wf_result.baseline_brier,
            brier_skill_pct=wf_result.brier_skill_pct,
            directional_hit_rate_pct=wf_result.directional_hit_rate_pct,
            validation_samples=wf_result.validation_samples,
            embargo_sessions=wf_result.embargo_sessions,
            calibration_source=wf_result.calibration_source,
        )
        if wf_result is not None
        else None
    )

    forecast = Forecast(
        ticker=ticker,
        direction=final_dir,
        benchmark="NIFTY 50 (^NSEI)",
        probability=final_prob,
        timeframe_weeks=timeframe_weeks,
        headline=headline,
        expected_relative_return_pct=cal["expected_rel_ret"],
        bull_case_return_pct=cal["bull_case_ret"],
        base_case_return_pct=cal["base_case_ret"],
        bear_case_return_pct=cal["bear_case_ret"],
        key_drivers=key_drivers,
        invalidation_triggers=invalidation_triggers,
        shock_delta_note=shock_delta_note,
        calibration=cal_metrics,
    )

    glossary = [
        {
            "term": "P/E Ratio",
            "meaning": "Price-to-Earnings ratio: how many rupees investors pay for ₹1 of a company's annual profit.",
        },
        {
            "term": "Beta",
            "meaning": "Measures how sharply a stock moves compared to the NIFTY 50 index (Beta > 1 means bigger swings).",
        },
        {
            "term": "Paper Portfolio",
            "meaning": "A simulated ₹10,00,000 practice portfolio with zero real money at risk and no live brokerage orders.",
        },
        {
            "term": "Drawdown Limit",
            "meaning": "A modeled risk limit (10% max) used to size stock weights, cash reserves, and stop-losses during portfolio stress tests.",
        },
        {
            "term": "Holdout Brier Score",
            "meaning": "Measures how accurate our past probability forecasts were on unseen test weeks (lower is better, and beating the baseline means real predictive skill).",
        },
    ]

    what_could_go_wrong = [
        f"Sector or earnings slowdown in {snapshot.sector} could push returns toward the bear case ({cal['bear_case_ret']:+.1f}%).",
        "Unexpected RBI interest rate moves or global FII outflows can increase short-term stock volatility.",
        f"Elevated 30-day volatility ({snapshot.volatility_30d_ann:.1f}%) may trigger automated stop-losses during sharp market gaps.",
    ]
    if quarantined_signals:
        what_could_go_wrong.append(
            f"Unverified market rumours ({len(quarantined_signals)} blocked today) can still cause temporary retail volatility even when ignored by fundamentals."
        )

    plain_language = PlainLanguageSummary(
        tldr_english=tldr_english,
        tldr_hindi=tldr_hindi,
        glossary=glossary,
        what_could_go_wrong=what_could_go_wrong,
    )

    elapsed_ms = max(1, int((time.perf_counter() - start_ts) * 1000))
    telemetry = CostTelemetry(
        llm_provider=llm_provider,
        model_used=model_used,
        cache_hits=0,
        input_tokens_est=in_tok,
        output_tokens_est=out_tok,
        estimated_cost_inr=cost_inr,
        latency_ms=elapsed_ms,
    )

    return debate_turns, forecast, plain_language, telemetry, shock_applied
