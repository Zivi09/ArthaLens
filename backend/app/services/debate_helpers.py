"""Helper utilities for calibration math, citation-grounded claim building, and Gemini synthesis."""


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


