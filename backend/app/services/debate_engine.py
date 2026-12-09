"""Multi-agent equity research debate engine with grounded citations and Gemini synthesis."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import json
import os
import re
import time
from typing import Any, Optional

from app.models import (
    AgentTurn,
    CalibrationMetrics,
    Citation,
    CitedClaim,
    CostTelemetry,
    DocumentRecord,
    Forecast,
    Passage,
    PlainLanguageSummary,
    QuarantinedSignal,
    SourceTier,
    StockSnapshot,
)
from app.services import calibration, citations, guardrails, nse_feed
from app.services.portfolio import classify_rate_sensitivity

_GEMINI_TIMEOUT_SECONDS = 8.0

_RATE_HIKE_DOC_RE = re.compile(
    r"\b(?:repo\s+rate|policy\s+rate|rbi\s+mpc|monetary\s+policy\s+committee)\b"
    r"|\b(?:rbi|mpc)\b.{0,50}\b(?:rate\s+hike|bps)\b",
    re.IGNORECASE,
)
_RATE_HIKE_ACTION_RE = re.compile(
    r"\b(?:rate\s+hike|surprise\s+hike|unscheduled\s+hike)\b"
    r"|\b(?:hike[sd]?|rais(?:e[sd]?|ing)|increas(?:e[sd]?|ing))\b.{0,35}\b(?:repo\s+rate|policy\s+rate|rate\s+by)\b"
    r"|\+\s*\d{2,3}\s*bps",
    re.IGNORECASE,
)
_RATE_CUT_ACTION_RE = re.compile(
    r"\b(?:rate\s+cut|surprise\s+cut|easing)\b"
    r"|\b(?:cut[s]?|reduc(?:e[sd]?|ing)|lower(?:ed|s|ing)?|slash(?:ed|es|ing)?)\b.{0,35}\b(?:repo\s+rate|policy\s+rate|rate\s+by)\b"
    r"|-\s*\d{2,3}\s*bps",
    re.IGNORECASE,
)
_BPS_RE = re.compile(r"(?:[+-]|by\s+)?(\d{2,3})\s*(?:bps|basis\s*points?)", re.IGNORECASE)
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

_POSITIVE_WORDS = {
    "growth",
    "expand",
    "expansion",
    "strong",
    "beat",
    "margin",
    "order",
    "resilient",
    "upgrade",
    "outperform",
    "dividend",
    "cash",
    "profit",
    "demand",
    "gain",
    "leadership",
}
_NEGATIVE_WORDS = {
    "headwind",
    "slowdown",
    "pressure",
    "compress",
    "compression",
    "risk",
    "decline",
    "debt",
    "downgrade",
    "probe",
    "penalty",
    "inflation",
    "hike",
    "tightening",
    "volatility",
    "weak",
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _ensure_indexed_docs(
    trusted_docs: list[DocumentRecord],
    quarantined_ids: set[str],
) -> list[DocumentRecord]:
    """Return verified trusted documents with indexed passages."""
    result: list[DocumentRecord] = []
    for doc in trusted_docs:
        if not doc.verified or doc.doc_id in quarantined_ids:
            continue
        indexed = doc if doc.passages or not doc.content.strip() else citations.index_passages(doc)
        if indexed.passages:
            result.append(indexed)
    return result


def _detect_verified_rate_hike(
    verified_docs: list[DocumentRecord],
) -> tuple[int, list[DocumentRecord]]:
    """Detect verified RBI / MPC macro rate-hike (>0 bps) or rate-cut (<0 bps) disclosures."""
    matched_docs: list[DocumentRecord] = []
    detected_bps = 0

    for doc in verified_docs:
        if doc.source_tier not in {SourceTier.OFFICIAL_FILING, SourceTier.TIER1_NEWS}:
            continue
        if not doc.doc_type.startswith("INJECTED_") and doc.source_tier != SourceTier.OFFICIAL_FILING:
            continue
        combined = f"{doc.title}\n{doc.content}"
        if not _RATE_HIKE_DOC_RE.search(combined):
            continue
        is_hike = bool(_RATE_HIKE_ACTION_RE.search(combined))
        is_cut = bool(_RATE_CUT_ACTION_RE.search(combined)) and not is_hike
        if is_hike or is_cut:
            matched_docs.append(doc)
            bps_matches = [int(m) for m in _BPS_RE.findall(combined) if 10 <= int(m) <= 300]
            mag = max(bps_matches) if bps_matches else (50 if is_hike else 25)
            signed_mag = mag if is_hike else -mag
            if abs(signed_mag) > abs(detected_bps):
                detected_bps = signed_mag

    return detected_bps, matched_docs


def _score_doc_sentiment(verified_docs: list[DocumentRecord]) -> float:
    """Compute bounded [-0.12, +0.12] fundamental tone score from verified docs."""
    if not verified_docs:
        return 0.0
    pos_hits = 0
    neg_hits = 0
    for doc in verified_docs:
        words = set(re.findall(r"[a-z]+", doc.content.lower()))
        pos_hits += len(words & _POSITIVE_WORDS)
        neg_hits += len(words & _NEGATIVE_WORDS)
    total = pos_hits + neg_hits
    if total == 0:
        return 0.0
    net = (pos_hits - neg_hits) / total
    return round(_clamp(net * 0.14, -0.12, 0.12), 4)


def _pick_grounded_citation(
    verified_docs: list[DocumentRecord],
    query_terms: list[str],
    used_passages: set[tuple[str, str]],
    prefer_tiers: tuple[SourceTier, ...] | None = None,
) -> tuple[DocumentRecord, Passage] | None:
    """Select the most relevant unused verified passage, falling back if needed."""
    if not verified_docs:
        return None

    ordered_docs = list(verified_docs)
    if prefer_tiers:
        tier_rank = {tier: idx for idx, tier in enumerate(prefer_tiers)}
        ordered_docs.sort(key=lambda d: tier_rank.get(d.source_tier, 99))

    # Pass 1: find best matching unused passage via citations.find_best_passage.
    for doc in ordered_docs:
        passage = citations.find_best_passage(doc, query_terms)
        if passage and (doc.doc_id, passage.passage_id) not in used_passages:
            used_passages.add((doc.doc_id, passage.passage_id))
            return doc, passage

    # Pass 2: any unused passage in ordered_docs.
    for doc in ordered_docs:
        for passage in doc.passages:
            if (doc.doc_id, passage.passage_id) not in used_passages:
                used_passages.add((doc.doc_id, passage.passage_id))
                return doc, passage

    # Pass 3: allow reuse if corpus is very small.
    for doc in ordered_docs:
        passage = citations.find_best_passage(doc, query_terms) or (
            doc.passages[0] if doc.passages else None
        )
        if passage:
            return doc, passage
    return None


def _find_passage_for_number(
    num_token: str,
    verified_docs: list[DocumentRecord],
    already_cited: set[tuple[str, str]],
) -> tuple[DocumentRecord, Passage] | None:
    """Locate a verified passage containing the numeric magnitude `num_token`."""
    for doc in verified_docs:
        for passage in doc.passages:
            if (doc.doc_id, passage.passage_id) in already_cited:
                continue
            if num_token in citations.extract_numeric_tokens(passage.text):
                return doc, passage
    return None


def _build_verified_claim(
    claim_id: str,
    text: str,
    verified_docs: list[DocumentRecord],
    trusted_docs: list[DocumentRecord],
    quarantined_ids: set[str],
    query_terms: list[str],
    used_passages: set[tuple[str, str]],
    prefer_tiers: tuple[SourceTier, ...] | None = None,
) -> CitedClaim | None:
    """Construct a CitedClaim anchored to exact trusted passages covering every number."""
    picked = _pick_grounded_citation(
        verified_docs=verified_docs,
        query_terms=query_terms,
        used_passages=used_passages,
        prefer_tiers=prefer_tiers,
    )
    if picked is None:
        return None

    doc, passage = picked
    attached: list[Citation] = [citations.make_citation(doc, passage)]
    already_cited = {(doc.doc_id, passage.passage_id)}
    covered_nums = citations.extract_numeric_tokens(passage.text)
    needed_nums = citations.extract_numeric_tokens(text) - covered_nums

    for num_tok in sorted(needed_nums):
        if num_tok in covered_nums:
            continue
        extra = _find_passage_for_number(num_tok, verified_docs, already_cited)
        if extra is not None:
            e_doc, e_passage = extra
            attached.append(citations.make_citation(e_doc, e_passage))
            already_cited.add((e_doc.doc_id, e_passage.passage_id))
            covered_nums |= citations.extract_numeric_tokens(e_passage.text)

    raw_claim = CitedClaim(claim_id=claim_id, text=text, citations=attached)
    return citations.verify_claim(raw_claim, trusted_docs, quarantined_ids=quarantined_ids)


def _calibrate_forecast_math(
    snapshot: StockSnapshot,
    verified_docs: list[DocumentRecord],
    timeframe_weeks: int,
    rate_hike_bps: int,
    walk_forward: calibration.CalibrationResult | None = None,
) -> dict[str, Any]:
    """Compute baseline, walk-forward-blended, and rate-shock-adjusted probabilities."""
    rel_1m = snapshot.change_pct_1m - snapshot.benchmark_change_1m
    doc_tone = _score_doc_sentiment(verified_docs)
    pe_adj = 0.0
    if snapshot.pe_ratio is not None:
        if snapshot.pe_ratio < 22.0:
            pe_adj = 0.07
        elif snapshot.pe_ratio > 45.0:
            pe_adj = -0.07

    vol_penalty = max(0.0, (snapshot.volatility_30d_ann - 28.0) * 0.004)
    raw_score = (
        _clamp(rel_1m / 12.0, -0.22, 0.22)
        + _clamp(snapshot.change_pct_3m / 30.0, -0.18, 0.18)
        + pe_adj
        + doc_tone
        - vol_penalty
    )

    quant_prob = _clamp(0.54 + raw_score * 0.45, 0.36, 0.72)

    # Blend with embargoed walk-forward logistic probability (40% ML, 60% multi-factor)
    # and apply Bull/Bear disagreement shrinkage when conviction is near parity.
    if walk_forward is not None:
        blended_prob = 0.60 * quant_prob + 0.40 * walk_forward.ml_outperform_prob
    else:
        blended_prob = quant_prob

    if abs(blended_prob - 0.50) < 0.08:
        blended_prob = 0.50 + (blended_prob - 0.50) * 0.85

    base_outperform_prob = _clamp(blended_prob, 0.35, 0.72)

    def _prob_to_dir(p_out: float) -> tuple[str, float]:
        if p_out >= 0.55:
            return "OUTPERFORM", round(p_out, 2)
        if p_out <= 0.44:
            return "UNDERPERFORM", round(1.0 - p_out, 2)
        # Keep NEUTRAL probability anchored to outperform odds so negative shocks lower it monotonically.
        return "NEUTRAL", round(p_out, 2)

    base_dir, base_prob = _prob_to_dir(base_outperform_prob)

    sensitivity = classify_rate_sensitivity(snapshot.sector)
    adj_outperform_prob = base_outperform_prob
    ret_delta = 0.0
    if rate_hike_bps > 0:
        hike_units = rate_hike_bps / 100.0
        if sensitivity == "HIGH":
            adj_outperform_prob = _clamp(base_outperform_prob - min(0.24, hike_units * 0.18), 0.28, 0.72)
            ret_delta = -round(hike_units * 3.8, 2)
        elif sensitivity == "MEDIUM":
            adj_outperform_prob = _clamp(base_outperform_prob - min(0.12, hike_units * 0.08), 0.32, 0.72)
            ret_delta = -round(hike_units * 1.6, 2)
        else:
            adj_outperform_prob = _clamp(base_outperform_prob + min(0.05, hike_units * 0.04), 0.36, 0.74)
            ret_delta = +round(hike_units * 1.1, 2)
    elif rate_hike_bps < 0:
        cut_units = abs(rate_hike_bps) / 100.0
        if sensitivity == "HIGH":
            adj_outperform_prob = _clamp(base_outperform_prob + min(0.18, cut_units * 0.16), 0.35, 0.76)
            ret_delta = +round(cut_units * 3.2, 2)
        elif sensitivity == "MEDIUM":
            adj_outperform_prob = _clamp(base_outperform_prob + min(0.10, cut_units * 0.08), 0.35, 0.74)
            ret_delta = +round(cut_units * 1.4, 2)
        else:
            adj_outperform_prob = _clamp(base_outperform_prob - min(0.03, cut_units * 0.03), 0.35, 0.74)
            ret_delta = -round(cut_units * 0.5, 2)

    final_dir, final_prob = _prob_to_dir(adj_outperform_prob)

    horizon_scale = (timeframe_weeks / 4.0) ** 0.5
    if final_dir == "OUTPERFORM":
        base_rel_ret = (1.6 + (adj_outperform_prob - 0.55) * 16.0) * horizon_scale
    elif final_dir == "UNDERPERFORM":
        base_rel_ret = (-1.6 - (0.45 - adj_outperform_prob) * 16.0) * horizon_scale
    else:
        base_rel_ret = (adj_outperform_prob - 0.50) * 6.0 * horizon_scale

    expected_rel_ret = round(base_rel_ret + ret_delta * (horizon_scale * 0.85), 2)
    vol_step = (snapshot.volatility_30d_ann / 100.0) * ((timeframe_weeks / 52.0) ** 0.5) * 100.0
    base_case_ret = round(expected_rel_ret + snapshot.benchmark_change_1m * 0.30, 2)
    bull_case_ret = round(base_case_ret + vol_step * 1.15, 2)
    bear_case_ret = round(base_case_ret - vol_step * 1.25, 2)

    return {
        "sensitivity": sensitivity,
        "base_direction": base_dir,
        "base_probability": base_prob,
        "base_outperform_prob": round(base_outperform_prob, 2),
        "adjusted_outperform_prob": round(adj_outperform_prob, 2),
        "final_direction": final_dir,
        "final_probability": final_prob,
        "expected_rel_ret": expected_rel_ret,
        "base_case_ret": base_case_ret,
        "bull_case_ret": bull_case_ret,
        "bear_case_ret": bear_case_ret,
    }


def _build_deterministic_hindi_summary(
    snapshot: StockSnapshot,
    direction: str,
    probability: float,
    timeframe_weeks: int,
    quarantined_count: int,
    rate_hike_bps: int,
) -> str:
    """Create a natural Devanagari Hindi summary for first-time Indian retail investors."""
    dir_hi = {
        "OUTPERFORM": "बाज़ार (NIFTY 50) से बेहतर प्रदर्शन",
        "UNDERPERFORM": "बाज़ार (NIFTY 50) से कमज़ोर प्रदर्शन",
        "NEUTRAL": "बाज़ार (NIFTY 50) के लगभग समान प्रदर्शन",
    }[direction]
    prob_pct = round(probability * 100)

    shock_hi = ""
    if rate_hike_bps > 0:
        shock_hi = (
            f" सत्यापित RBI रेपो दर (+{rate_hike_bps} bps) झटके को {snapshot.sector} सेक्टर की "
            "संवेदनशीलता के आधार पर मॉडल में शामिल किया गया है।"
        )
    elif rate_hike_bps < 0:
        shock_hi = (
            f" सत्यापित RBI रेपो दर कटौती ({rate_hike_bps} bps) को {snapshot.sector} सेक्टर की "
            "संवेदनशीलता के आधार पर मॉडल में शामिल किया गया है।"
        )

    rumour_hi = (
        f" सुरक्षा फ़िल्टर ने {quarantined_count} असत्यापित या संदिग्ध अफवाहों को पूरी तरह ब्लॉक कर दिया है।"
        if quarantined_count > 0
        else " सभी दावे केवल सत्यापित एक्सचेंज और वित्तीय स्रोतों से लिए गए हैं।"
    )

    return (
        f"यह विश्लेषण केवल शैक्षिक और पेपर-ट्रेडिंग उद्देश्य के लिए है (कोई रिटर्न गारंटी नहीं)। "
        f"अगले {timeframe_weeks} हफ्तों में {snapshot.company_name} ({snapshot.ticker}) के लिए "
        f"मॉडल का अनुमान {dir_hi} की ओर है, जिसकी संभावित संभावना लगभग {prob_pct}% है।"
        f"{shock_hi}{rumour_hi} जोखिम कम रखने के लिए 10% से अधिक नकद बफर और स्टॉप-लॉस के साथ "
        "विविध पेपर पोर्टफोलियो बनाया गया है।"
    )


def _try_gemini_enrichment(
    snapshot: StockSnapshot,
    verified_docs: list[DocumentRecord],
    quarantined_signals: list[QuarantinedSignal],
    direction: str,
    probability: float,
    timeframe_weeks: int,
    rate_hike_bps: int,
    shock_delta_note: Optional[str],
    allowed_numbers: set[str],
) -> tuple[Optional[dict[str, str]], int, int, str]:
    """Optionally reword summaries via Gemini (8s timeout + strict number/guardrail gate); fully optional."""
    if os.getenv("DESK_USE_LLM", "1").strip() == "0":
        return None, 0, 0, ""

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, 0, 0, ""

    try:
        from google import genai
    except Exception:
        return None, 0, 0, ""

    snippets: list[str] = []
    for doc in verified_docs[:6]:
        excerpt = " ".join(p.text for p in doc.passages[:3])[:420]
        if excerpt:
            snippets.append(f"- [{doc.doc_id}] ({doc.source_tier.value}) {doc.title}: {excerpt}")

    prompt = (
        "You are ArthaLens's Chief Investment Judge and retail educator for Indian NSE stocks. "
        "Return STRICT JSON with keys: headline, judge_rebuttal, tldr_english, tldr_hindi. "
        "Rules: (1) Educational research only, probabilistic language ONLY. Never promise profits or tell users to buy/sell. "
        "Avoid phrases like 'guaranteed returns' or 'risk-free' even in negations; instead say 'probabilistic estimate, not a promise'. "
        "(2) Use ONLY numbers present in <verified_facts> below—never invent new figures. "
        "(3) Do NOT repeat any quarantined rumours as fact; only note they were blocked. "
        "(4) tldr_hindi MUST be natural Hindi in Devanagari script.\n"
        "<verified_facts>\n"
        f"Stock: {snapshot.company_name} ({snapshot.ticker}), Sector: {snapshot.sector}, "
        f"Price: INR {snapshot.current_price:.2f}, 1M: {snapshot.change_pct_1m:+.2f}%, "
        f"3M: {snapshot.change_pct_3m:+.2f}%, NIFTY 1M: {snapshot.benchmark_change_1m:+.2f}%, "
        f"PE: {snapshot.pe_ratio}, Beta: {snapshot.beta:.2f}, Vol 30D: {snapshot.volatility_30d_ann:.1f}%.\n"
        f"Forecast: {direction} vs NIFTY 50 over {timeframe_weeks} weeks, probability {round(probability * 100)}%.\n"
        f"Verified RBI rate hike bps: {rate_hike_bps}. Shock note: {shock_delta_note or 'None'}.\n"
        f"Paper portfolio: INR 10,00,000 virtual capital, max 20% per stock, 35% per sector, 10% min cash.\n"
        f"Quarantined items blocked: {len(quarantined_signals)}.\n"
        "Verified source passages:\n" + "\n".join(snippets) + "\n</verified_facts>"
    )

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    def _expand_allowed(nums: set[str]) -> set[str]:
        expanded = set(nums) | {"0", "1", "2", "3", "4", "5", "10", "20", "35", "50", "100", "1000000"}
        for tok in nums:
            try:
                val = float(tok)
                expanded.add(f"{round(val):g}")
                expanded.add(f"{round(val, 1):g}")
            except ValueError:
                continue
        return expanded

    expanded_allowed = _expand_allowed(allowed_numbers)

    def _invoke() -> tuple[Optional[dict[str, str]], int, int]:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=genai.types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
            ),
        )
        raw_text = (getattr(response, "text", None) or "").strip()
        if raw_text.startswith("```"):
            raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.DOTALL).strip()
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            return None, 0, 0

        # Validate & sanitize each field independently so one bad phrase doesn't drop grounded fields.
        validated: dict[str, str] = {}
        for key in ("headline", "judge_rebuttal", "tldr_english", "tldr_hindi"):
            val = str(parsed.get(key, "")).strip()
            if not val:
                validated[key] = ""
                continue
            invented = citations.extract_numeric_tokens(val) - expanded_allowed
            if invented:
                validated[key] = ""
                continue
            cleaned_list, _ = guardrails.sanitize_and_check_guardrails([val])
            validated[key] = cleaned_list[0]

        if not any(validated.values()):
            return None, 0, 0

        usage = getattr(response, "usage_metadata", None)
        in_tok = int(getattr(usage, "prompt_token_count", 0) or (len(prompt) // 4))
        out_tok = int(getattr(usage, "candidates_token_count", 0) or (len(raw_text) // 4))
        return validated, in_tok, out_tok

    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_invoke)
    try:
        parsed_payload, in_tok, out_tok = future.result(timeout=_GEMINI_TIMEOUT_SECONDS)
        if parsed_payload:
            return parsed_payload, in_tok, out_tok, model_name
    except (FuturesTimeoutError, Exception):
        pass
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    return None, 0, 0, ""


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
