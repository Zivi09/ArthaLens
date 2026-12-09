/**
 * Shared TypeScript interfaces matching backend/app/models.py exactly.
 */

export type SourceTier =
  | "OFFICIAL_FILING"
  | "MARKET_DATA"
  | "TIER1_NEWS"
  | "SOCIAL_RUMOUR"
  | "USER_INJECTED";

export type ManipulationFlagType =
  | "PROMPT_INJECTION"
  | "HIDDEN_TEXT_ATTACK"
  | "COORDINATED_HYPE"
  | "UNVERIFIED_FRAUD_RUMOUR"
  | "GUARANTEED_RETURN_BAIT"
  | "UNCORROBORATED_SOURCE";

export interface Passage {
  passage_id: string;
  doc_id: string;
  text: string;
  start_char: number;
  end_char: number;
  passage_sha256?: string;
}

export interface DocumentRecord {
  doc_id: string;
  ticker: string;
  title: string;
  source: string;
  source_tier: SourceTier;
  url: string;
  published_at: string;
  doc_type: string;
  content: string;
  passages: Passage[];
  verified: boolean;
  trust_score: number;
}

export interface QuarantinedSignal {
  doc_id: string;
  title: string;
  source: string;
  raw_excerpt: string;
  sanitized_excerpt: string;
  flag_types: ManipulationFlagType[];
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  reason: string;
  matched_patterns: string[];
  corroboration_checked: boolean;
  corroboration_result: string;
  quarantined: boolean;
}

export interface Citation {
  doc_id: string;
  passage_id: string;
  source_title: string;
  source_url: string;
  passage_quote: string;
  passage_sha256?: string;
  verified_in_corpus: boolean;
}

export interface CitedClaim {
  claim_id: string;
  text: string;
  citations: Citation[];
  verification_status: "VERIFIED" | "REJECTED_UNSOURCED" | "REJECTED_QUARANTINED";
}

export interface StockSnapshot {
  ticker: string;
  company_name: string;
  sector: string;
  current_price: number;
  currency: string;
  change_pct_1d: number;
  change_pct_1m: number;
  change_pct_3m: number;
  market_cap_cr: number | null;
  pe_ratio: number | null;
  pb_ratio: number | null;
  dividend_yield: number | null;
  beta: number;
  volatility_30d_ann: number;
  benchmark_ticker: string;
  benchmark_change_1m: number;
  data_source: string;
  as_of: string;
  is_live: boolean;
  live_quote_note?: string | null;
}

export type AgentStance =
  | "BULLISH"
  | "BEARISH"
  | "NEUTRAL"
  | "CAUTIOUS"
  | "JUDGE_SYNTHESIS";

export interface AgentTurn {
  agent_name: string;
  role: string;
  stance: AgentStance;
  confidence: number;
  thesis_points: CitedClaim[];
  rebuttal: string;
  rejected_claims_count: number;
}

export type ForecastDirection = "OUTPERFORM" | "UNDERPERFORM" | "NEUTRAL";

export interface CalibrationMetrics {
  ml_outperform_prob: number;
  holdout_brier: number;
  baseline_brier: number;
  brier_skill_pct: number;
  directional_hit_rate_pct?: number | null;
  validation_samples: number;
  embargo_sessions: number;
  calibration_source: string;
}

export interface Forecast {
  ticker: string;
  direction: ForecastDirection;
  benchmark: string;
  probability: number;
  timeframe_weeks: number;
  headline: string;
  expected_relative_return_pct: number;
  bull_case_return_pct: number;
  base_case_return_pct: number;
  bear_case_return_pct: number;
  key_drivers: CitedClaim[];
  invalidation_triggers: string[];
  shock_delta_note: string | null;
  calibration?: CalibrationMetrics | null;
}

export interface PortfolioPosition {
  ticker: string;
  company_name: string;
  sector: string;
  weight_pct: number;
  allocated_inr: number;
  shares: number;
  entry_price: number;
  current_price: number;
  beta: number;
  stop_loss_pct: number;
  rationale: string;
  paper_only: boolean;
}

export interface RiskLimits {
  max_position_pct: number;
  max_sector_pct: number;
  max_portfolio_drawdown_pct: number;
  min_cash_buffer_pct: number;
}

export interface StressTestScenario {
  scenario_id: string;
  name: string;
  description: string;
  portfolio_impact_pct: number;
  projected_drawdown_pct: number;
  breaches_drawdown_limit: boolean;
  mitigation_action: string;
  sector_impacts: Record<string, number>;
}

export interface LimitCheckItem {
  name?: string;
  rule?: string;
  limit?: string | number;
  actual?: string | number;
  passed?: boolean;
  status?: string;
  detail?: string;
  [key: string]: unknown;
}

export type InvestorProfile = "CAUTIOUS" | "BALANCED" | "ADVENTUROUS";

export interface PortfolioState {
  risk_profile?: InvestorProfile;
  total_capital_inr: number;
  cash_inr: number;
  cash_pct: number;
  positions: PortfolioPosition[];
  sector_exposures: Record<string, number>;
  limits: RiskLimits;
  limit_checks: LimitCheckItem[];
  stress_tests: StressTestScenario[];
  paper_trading_only: boolean;
}

export interface GlossaryItem {
  term: string;
  definition: string;
  [key: string]: string;
}

export interface PlainLanguageSummary {
  tldr_english: string;
  tldr_hindi: string;
  glossary: GlossaryItem[];
  what_could_go_wrong: string[];
  reading_level_note: string;
}

export interface GuardrailsReport {
  is_educational_only: boolean;
  paper_trades_only: boolean;
  no_promised_returns: boolean;
  risk_disclosure: string;
  sebi_disclaimer: string;
  blocked_phrases_count: number;
  violations_found: string[];
}

export interface CostTelemetry {
  llm_provider: string;
  model_used: string;
  cache_hits: number;
  input_tokens_est: number;
  output_tokens_est: number;
  estimated_cost_inr: number;
  latency_ms: number;
}

export type ShockPresetType = "RATE_HIKE" | "FAKE_FRAUD" | "POISONED_DOC" | "CUSTOM";

export interface ShockInjectionRequest {
  ticker: string;
  title: string;
  source: string;
  source_tier: SourceTier;
  content: string;
  preset_type?: ShockPresetType | null;
  risk_profile?: InvestorProfile;
}

export interface AnalyzeRequest {
  ticker: string;
  timeframe_weeks?: number;
  capital_inr?: number;
  risk_profile?: InvestorProfile;
  injected_items?: ShockInjectionRequest[];
  force_refresh?: boolean;
}

export interface CitationAudit {
  total_claims: number;
  verified_claims: number;
  rejected_claims: number;
  citation_accuracy_pct: number;
}

export interface ShockAppliedMeta {
  title?: string;
  source?: string;
  source_tier?: string;
  preset_type?: string | null;
  quarantined?: boolean;
  status?: string;
  delta_summary?: string;
  probability_before?: number;
  probability_after?: number;
  direction_before?: string;
  direction_after?: string;
  [key: string]: unknown;
}

export interface AnalysisResponse {
  analysis_id: string;
  ticker: string;
  generated_at: string;
  snapshot: StockSnapshot;
  trusted_documents: DocumentRecord[];
  quarantined_signals: QuarantinedSignal[];
  debate_turns: AgentTurn[];
  forecast: Forecast;
  citation_audit: CitationAudit;
  portfolio: PortfolioState;
  plain_language: PlainLanguageSummary;
  guardrails: GuardrailsReport;
  telemetry: CostTelemetry;
  shock_applied: ShockAppliedMeta | null;
}

export interface StockListItem {
  ticker: string;
  company_name: string;
  sector: string;
  short_name?: string;
}

export interface HealthResponse {
  status: string;
  service?: string;
  llm_provider?: string;
  model?: string;
  [key: string]: unknown;
}

export interface ShockPresetOption {
  preset_type: Exclude<ShockPresetType, "CUSTOM">;
  label: string;
  badge: string;
  description: string;
  payload: ShockInjectionRequest;
}
