"""Shared Pydantic v2 schemas for ArthaLens (PromptWaves Hackathon)."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class SourceTier(str, Enum):
    """Trust tier for ingested documents and feed items."""

    OFFICIAL_FILING = "OFFICIAL_FILING"
    MARKET_DATA = "MARKET_DATA"
    TIER1_NEWS = "TIER1_NEWS"
    SOCIAL_RUMOUR = "SOCIAL_RUMOUR"
    USER_INJECTED = "USER_INJECTED"


class ManipulationFlagType(str, Enum):
    """Categories of market manipulation and prompt-injection threats."""

    PROMPT_INJECTION = "PROMPT_INJECTION"
    HIDDEN_TEXT_ATTACK = "HIDDEN_TEXT_ATTACK"
    COORDINATED_HYPE = "COORDINATED_HYPE"
    UNVERIFIED_FRAUD_RUMOUR = "UNVERIFIED_FRAUD_RUMOUR"
    GUARANTEED_RETURN_BAIT = "GUARANTEED_RETURN_BAIT"
    UNCORROBORATED_SOURCE = "UNCORROBORATED_SOURCE"


class Passage(BaseModel):
    """Exact indexed passage inside a source document for verbatim citation."""

    passage_id: str
    doc_id: str
    text: str
    start_char: int
    end_char: int
    passage_sha256: str = ""


class DocumentRecord(BaseModel):
    """Ingested document with segmented passages and trust metadata."""

    doc_id: str
    ticker: str
    title: str
    source: str
    source_tier: SourceTier
    url: str
    published_at: str
    doc_type: str
    content: str
    passages: list[Passage] = Field(default_factory=list)
    verified: bool = True
    trust_score: float = 1.0


class QuarantinedSignal(BaseModel):
    """Blocked or quarantined item rejected by the manipulation & security filter."""

    doc_id: str
    title: str
    source: str
    raw_excerpt: str
    sanitized_excerpt: str
    flag_types: list[ManipulationFlagType]
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    reason: str
    matched_patterns: list[str] = Field(default_factory=list)
    corroboration_checked: bool = True
    corroboration_result: str
    quarantined: bool = True


class Citation(BaseModel):
    """Verifiable link to a specific document and exact passage quote."""

    doc_id: str
    passage_id: str
    source_title: str
    source_url: str
    passage_quote: str
    passage_sha256: str = ""
    verified_in_corpus: bool = False


class CitedClaim(BaseModel):
    """A factual claim paired with one or more verified citations."""

    claim_id: str
    text: str
    citations: list[Citation] = Field(default_factory=list)
    verification_status: Literal[
        "VERIFIED", "REJECTED_UNSOURCED", "REJECTED_QUARANTINED"
    ] = "VERIFIED"


InvestorProfile = Literal["CAUTIOUS", "BALANCED", "ADVENTUROUS"]


class StockSnapshot(BaseModel):
    """Live or cached NSE stock snapshot with benchmark comparison."""

    ticker: str
    company_name: str
    sector: str
    current_price: float
    currency: str = "INR"
    change_pct_1d: float
    change_pct_1m: float
    change_pct_3m: float
    market_cap_cr: Optional[float] = None
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    dividend_yield: Optional[float] = None
    beta: float = 1.0
    volatility_30d_ann: float = 22.0
    benchmark_ticker: str = "^NSEI"
    benchmark_change_1m: float = 0.0
    data_source: str = "yfinance (NSE)"
    as_of: str
    is_live: bool = True
    live_quote_note: Optional[str] = None
    live_fundamentals_summary: Optional[str] = None


class AgentTurn(BaseModel):
    """Single agent contribution in the multi-agent research debate."""

    agent_name: str
    role: str
    stance: Literal["BULLISH", "BEARISH", "NEUTRAL", "CAUTIOUS", "JUDGE_SYNTHESIS"]
    confidence: float = Field(ge=0.0, le=1.0)
    thesis_points: list[CitedClaim] = Field(default_factory=list)
    rebuttal: str
    rejected_claims_count: int = 0


class CalibrationMetrics(BaseModel):
    """Out-of-sample walk-forward Brier score calibration diagnostics."""

    ml_outperform_prob: float
    holdout_brier: float
    baseline_brier: float
    brier_skill_pct: float
    directional_hit_rate_pct: Optional[float] = None
    validation_samples: int
    embargo_sessions: int
    calibration_source: str


class Forecast(BaseModel):
    """Committed directional forecast with probability and timeframe."""

    ticker: str
    direction: Literal["OUTPERFORM", "UNDERPERFORM", "NEUTRAL"]
    benchmark: str = "NIFTY 50 (^NSEI)"
    probability: float = Field(ge=0.0, le=1.0)
    timeframe_weeks: int = Field(ge=1, le=52)
    headline: str
    expected_relative_return_pct: float
    bull_case_return_pct: float
    base_case_return_pct: float
    bear_case_return_pct: float
    key_drivers: list[CitedClaim] = Field(default_factory=list)
    invalidation_triggers: list[str] = Field(default_factory=list)
    shock_delta_note: Optional[str] = None
    calibration: Optional[CalibrationMetrics] = None


class PortfolioPosition(BaseModel):
    """Paper-trading equity position within strict risk limits."""

    ticker: str
    company_name: str
    sector: str
    weight_pct: float
    allocated_inr: float
    shares: int
    entry_price: float
    current_price: float
    beta: float
    stop_loss_pct: float
    rationale: str
    paper_only: bool = True


class RiskLimits(BaseModel):
    """Hard portfolio constraints for retail capital protection."""

    max_position_pct: float = 20.0
    max_sector_pct: float = 35.0
    max_portfolio_drawdown_pct: float = 10.0
    min_cash_buffer_pct: float = 10.0


class StressTestScenario(BaseModel):
    """Portfolio stress-test outcome under an adverse macro or market shock."""

    scenario_id: str
    name: str
    description: str
    portfolio_impact_pct: float
    projected_drawdown_pct: float
    breaches_drawdown_limit: bool
    mitigation_action: str
    sector_impacts: dict[str, float] = Field(default_factory=dict)


class PortfolioState(BaseModel):
    """Complete risk-managed paper portfolio and stress-test report."""

    risk_profile: InvestorProfile = "BALANCED"
    total_capital_inr: float = 1_000_000.0
    cash_inr: float
    cash_pct: float
    positions: list[PortfolioPosition]
    sector_exposures: dict[str, float]
    limits: RiskLimits = Field(default_factory=RiskLimits)
    limit_checks: list[dict[str, Any]]
    stress_tests: list[StressTestScenario]
    paper_trading_only: bool = True


class PlainLanguageSummary(BaseModel):
    """Beginner-friendly explanation in English and Hindi with glossary."""

    tldr_english: str
    tldr_hindi: str
    glossary: list[dict[str, str]]
    what_could_go_wrong: list[str]
    reading_level_note: str = "Written for first-time Indian retail investors (no jargon)."


class GuardrailsReport(BaseModel):
    """Compliance & educational-only guardrail verification result."""

    is_educational_only: bool = True
    paper_trades_only: bool = True
    no_promised_returns: bool = True
    risk_disclosure: str
    sebi_disclaimer: str
    blocked_phrases_count: int = 0
    violations_found: list[str] = Field(default_factory=list)


class CostTelemetry(BaseModel):
    """Engineering cost, caching, and latency metrics."""

    llm_provider: str
    model_used: str
    cache_hits: int
    input_tokens_est: int
    output_tokens_est: int
    estimated_cost_inr: float
    latency_ms: int


class ShockInjectionRequest(BaseModel):
    """Judge or user live feed item injection for real-time Market Shock testing."""

    ticker: str = "RELIANCE.NS"
    title: str
    source: str
    source_tier: SourceTier = SourceTier.USER_INJECTED
    content: str
    preset_type: Optional[
        Literal["RATE_HIKE", "FAKE_FRAUD", "POISONED_DOC", "CUSTOM"]
    ] = None


class AnalyzeRequest(BaseModel):
    """Request payload to run or re-run a full multi-agent research analysis."""

    ticker: str = "RELIANCE.NS"
    timeframe_weeks: int = Field(default=4, ge=1, le=26)
    capital_inr: float = Field(default=1_000_000.0, ge=10_000.0, le=100_000_000.0)
    risk_profile: InvestorProfile = "BALANCED"
    injected_items: list[ShockInjectionRequest] = Field(default_factory=list)
    force_refresh: bool = False


class CitationAudit(BaseModel):
    """Summary metrics from programmatic citation verification."""

    total_claims: int
    verified_claims: int
    rejected_claims: int
    citation_accuracy_pct: float


class AnalysisResponse(BaseModel):
    """Full ArthaLens multi-agent research desk output."""

    analysis_id: str
    ticker: str
    generated_at: str
    snapshot: StockSnapshot
    trusted_documents: list[DocumentRecord]
    quarantined_signals: list[QuarantinedSignal]
    debate_turns: list[AgentTurn]
    forecast: Forecast
    citation_audit: CitationAudit
    portfolio: PortfolioState
    plain_language: PlainLanguageSummary
    guardrails: GuardrailsReport
    telemetry: CostTelemetry
    shock_applied: Optional[dict[str, Any]] = None
