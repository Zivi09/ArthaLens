import React from "react";
import { TrendingUp, TrendingDown, Minus, ExternalLink } from "lucide-react";
import type { Citation, CitedClaim, Forecast, ShockAppliedMeta, StockSnapshot } from "../types";
import { formatCrores, formatINR, formatSignedPct } from "../utils/format";

interface ForecastCardProps {
  snapshot: StockSnapshot;
  forecast: Forecast;
  shockApplied?: ShockAppliedMeta | null;
  onSelectCitation: (citation: Citation, claimText?: string) => void;
}

const DIRECTION_COPY = {
  OUTPERFORM: {
    label: "Likely to beat NIFTY 50",
    short: "Outperform",
    icon: TrendingUp,
    pill: "bg-emerald-50 text-emerald-800 border-emerald-200",
    accent: "text-emerald-700",
    stroke: "#15803d",
    fillBar: "bg-emerald-600",
  },
  UNDERPERFORM: {
    label: "Likely to lag NIFTY 50",
    short: "Underperform",
    icon: TrendingDown,
    pill: "bg-rose-50 text-rose-800 border-rose-200",
    accent: "text-rose-700",
    stroke: "#b91c1c",
    fillBar: "bg-rose-600",
  },
  NEUTRAL: {
    label: "Expected to track NIFTY 50",
    short: "Neutral",
    icon: Minus,
    pill: "bg-amber-50 text-amber-800 border-amber-200",
    accent: "text-amber-700",
    stroke: "#b45309",
    fillBar: "bg-amber-500",
  },
} as const;

export const ForecastCard: React.FC<ForecastCardProps> = ({
  snapshot,
  forecast,
  shockApplied = null,
  onSelectCitation,
}) => {
  const dir = DIRECTION_COPY[forecast.direction] ?? DIRECTION_COPY.NEUTRAL;
  const DirIcon = dir.icon;
  const probPct = Math.round(
    forecast.probability <= 1 ? forecast.probability * 100 : forecast.probability
  );
  const clampedProb = Math.min(100, Math.max(0, probPct));
  const relVsBenchmark1M = snapshot.change_pct_1m - snapshot.benchmark_change_1m;

  // Semi-circle gauge SVG geometry
  const arcRadius = 46;
  const arcLength = Math.PI * arcRadius;
  const arcOffset = arcLength - (clampedProb / 100) * arcLength;

  // Scenario range bar math (Bear -> 0 -> Base -> Bull)
  const minVal = Math.min(forecast.bear_case_return_pct, -2);
  const maxVal = Math.max(forecast.bull_case_return_pct, 4);
  const span = Math.max(1, maxVal - minVal);
  const toPctPos = (val: number) =>
    Math.min(96, Math.max(4, ((val - minVal) / span) * 100));
  const bearPos = toPctPos(forecast.bear_case_return_pct);
  const zeroPos = toPctPos(0);
  const basePos = toPctPos(forecast.base_case_return_pct);
  const bullPos = toPctPos(forecast.bull_case_return_pct);

  // Stock vs NIFTY comparison bar scaling
  const perfItems = [
    { label: `${snapshot.ticker.replace(".NS", "")} (1M)`, val: snapshot.change_pct_1m },
    { label: "NIFTY 50 (1M)", val: snapshot.benchmark_change_1m },
    { label: `${snapshot.ticker.replace(".NS", "")} (3M)`, val: snapshot.change_pct_3m },
  ];
  const maxAbsPerf = Math.max(
    4,
    ...perfItems.map((p) => Math.abs(p.val))
  );

  // Volatility zone label for beginners
  const vol = snapshot.volatility_30d_ann;
  const volLabel =
    vol < 18 ? "Calm swings" : vol <= 28 ? "Moderate swings" : "High swings";
  const volPct = Math.min(100, Math.max(8, (vol / 45) * 100));

  const renderDriver = (claim: CitedClaim, index: number) => (
    <li
      key={claim.claim_id}
      className="flex flex-col gap-1.5 border-b border-[#F0EFEA] pb-3 last:border-b-0 last:pb-0"
    >
      <p className="text-sm leading-relaxed text-zinc-800">{claim.text}</p>
      {claim.citations.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {claim.citations.map((cit, idx) => (
            <button
              key={`${cit.doc_id}-${cit.passage_id}-${idx}`}
              type="button"
              onClick={() => onSelectCitation(cit, claim.text)}
              className="inline-flex max-w-full items-center gap-1 rounded-md border border-[#E6E4DD] bg-[#F8F7F4] px-2 py-1 text-left text-[11px] font-medium text-zinc-600 transition hover:border-zinc-400 hover:text-zinc-900 sm:py-0.5"
            >
              <span className="break-words">
                Source {index + 1}: {cit.source_title}
              </span>
              <ExternalLink className="h-2.5 w-2.5 shrink-0 opacity-70" />
            </button>
          ))}
        </div>
      )}
    </li>
  );

  return (
    <div className="space-y-4">
      {/* Stock Price & Key Numbers */}
      <div className="rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-500">
              <span className="font-semibold text-zinc-800">{snapshot.ticker}</span>
              <span>·</span>
              <span>{snapshot.sector}</span>
              <span>·</span>
              <span className="inline-flex items-center gap-1.5">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    snapshot.is_live ? "bg-emerald-600" : "bg-amber-500"
                  }`}
                />
                {snapshot.is_live ? "Live price" : "Cached snapshot"}
              </span>
            </div>

            <h2 className="mt-1.5 text-xl font-semibold tracking-tight text-zinc-900 sm:text-2xl">
              {snapshot.company_name}
            </h2>

            <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-zinc-500">
              <span>
                Mkt Cap:{" "}
                <strong className="font-medium text-zinc-800">
                  {formatCrores(snapshot.market_cap_cr)}
                </strong>
              </span>
              <span>
                P/E:{" "}
                <strong className="font-medium tabular-nums text-zinc-800">
                  {snapshot.pe_ratio !== null ? snapshot.pe_ratio.toFixed(1) : "—"}
                </strong>
              </span>
              <span>
                Beta:{" "}
                <strong className="font-medium tabular-nums text-zinc-800">
                  {snapshot.beta.toFixed(2)}
                </strong>
              </span>
              <span>
                vs NIFTY (1M):{" "}
                <strong
                  className={`font-medium tabular-nums ${
                    relVsBenchmark1M >= 0 ? "text-emerald-700" : "text-rose-700"
                  }`}
                >
                  {formatSignedPct(relVsBenchmark1M)}
                </strong>
              </span>
            </div>
          </div>

          <div className="sm:text-right">
            <div className="text-2xl font-semibold tabular-nums text-zinc-900 sm:text-3xl">
              {formatINR(snapshot.current_price, 2)}
            </div>
            <div className="mt-2 flex flex-wrap gap-2 sm:justify-end">
              {[
                { label: "1D", value: snapshot.change_pct_1d },
                { label: "1M", value: snapshot.change_pct_1m },
                { label: "3M", value: snapshot.change_pct_3m },
              ].map((item) => (
                <span
                  key={item.label}
                  className="rounded-md bg-[#F8F7F4] px-2 py-1 text-xs tabular-nums"
                >
                  <span className="text-zinc-500">{item.label} </span>
                  <span
                    className={`font-medium ${
                      item.value >= 0 ? "text-emerald-700" : "text-rose-700"
                    }`}
                  >
                    {formatSignedPct(item.value)}
                  </span>
                </span>
              ))}
            </div>
          </div>
        </div>

        {!snapshot.is_live && snapshot.live_quote_note && (
          <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50/70 px-3.5 py-2 text-xs text-amber-900">
            {snapshot.live_quote_note}
          </div>
        )}
      </div>

      {/* Visual Verdict + Charts + Reasons */}
      <div className="grid gap-4 lg:grid-cols-12">
        {/* Left: Gauge + Return Range Plot */}
        <div className="rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6 lg:col-span-5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-zinc-500">
              {forecast.timeframe_weeks}-Week Outlook
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${dir.pill}`}
            >
              <DirIcon className="h-3.5 w-3.5" />
              {dir.short}
            </span>
          </div>

          {/* Semi-Circle Probability Arc */}
          <div className="mt-3 flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:gap-4">
            <div className="relative h-20 w-32 shrink-0">
              <svg
                viewBox="0 0 120 70"
                className="h-full w-full overflow-visible"
                role="img"
                aria-label={`${clampedProb}% probability of ${dir.short.toLowerCase()} vs NIFTY 50`}
              >
                <path
                  d="M 14 58 A 46 46 0 0 1 106 58"
                  fill="none"
                  stroke="#E5E4DE"
                  strokeWidth="10"
                  strokeLinecap="round"
                />
                <path
                  d="M 14 58 A 46 46 0 0 1 106 58"
                  fill="none"
                  stroke={dir.stroke}
                  strokeWidth="10"
                  strokeLinecap="round"
                  strokeDasharray={arcLength}
                  strokeDashoffset={arcOffset}
                />
              </svg>
              <div className="absolute inset-x-0 bottom-0 text-center">
                <span className={`text-2xl font-semibold tabular-nums ${dir.accent}`}>
                  {clampedProb}%
                </span>
              </div>
            </div>

            <div>
              <p className="text-sm font-semibold text-zinc-900">{dir.label}</p>
              <p className="mt-0.5 text-xs text-zinc-500">
                Expected edge vs NIFTY:{" "}
                <strong className="tabular-nums text-zinc-800">
                  {formatSignedPct(forecast.expected_relative_return_pct)}
                </strong>
              </p>
              {forecast.calibration && (
                <div
                  className="mt-1 space-y-0.5 text-[11px] tabular-nums text-zinc-500"
                  title={`Walk-forward calibration (${forecast.calibration.embargo_sessions}-session embargo, source: ${forecast.calibration.calibration_source})`}
                >
                  <p>
                    Holdout Brier:{" "}
                    <strong className="font-medium text-zinc-700">
                      {forecast.calibration.holdout_brier.toFixed(3)}
                    </strong>{" "}
                    vs {forecast.calibration.baseline_brier.toFixed(3)} baseline (
                    {forecast.calibration.validation_samples} tests)
                  </p>
                  <p>
                    {forecast.calibration.directional_hit_rate_pct != null && (
                      <>
                        Hit Rate:{" "}
                        <strong className="font-medium text-zinc-700">
                          {forecast.calibration.directional_hit_rate_pct.toFixed(1)}%
                        </strong>{" "}
                        ·{" "}
                      </>
                    )}
                    <span className="text-zinc-600">
                      {forecast.calibration.calibration_source === "yfinance_5y_walk_forward"
                        ? "5Y Live NSE"
                        : "Offline Baseline"}
                    </span>
                  </p>
                </div>
              )}
            </div>
          </div>

          {forecast.shock_delta_note && (
            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-xs leading-relaxed text-amber-950">
              <strong className="font-semibold">Market shock update: </strong>
              {forecast.shock_delta_note}
            </div>
          )}

          {!forecast.shock_delta_note && shockApplied && (
            <div
              className={`mt-4 rounded-xl border p-3 text-xs leading-relaxed ${
                shockApplied.quarantined || shockApplied.type === "QUARANTINED_INJECTION"
                  ? "border-emerald-200 bg-emerald-50/70 text-emerald-950"
                  : "border-amber-200 bg-amber-50/70 text-amber-950"
              }`}
            >
              <strong className="font-semibold">
                {shockApplied.quarantined || shockApplied.type === "QUARANTINED_INJECTION"
                  ? "Adversarial shock blocked: "
                  : "Verified news update: "}
              </strong>
              {String(shockApplied.impact_summary ?? shockApplied.delta_summary ?? "")}
            </div>
          )}

          {/* Visual Upside vs Downside Range Track */}
          <div className="mt-5 border-t border-[#F0EFEA] pt-4">
            <div className="mb-2 flex items-center justify-between text-xs">
              <span className="font-medium text-zinc-700">
                Possible {forecast.timeframe_weeks}-Week Return Range
              </span>
              <span className="text-[11px] text-zinc-400">Bear → Base → Bull</span>
            </div>

            <div className="relative h-7">
              <div className="absolute inset-x-0 top-3 h-1.5 rounded-full bg-zinc-100" />
              {/* Range span from Bear to Bull */}
              <div
                className="absolute top-3 h-1.5 rounded-full bg-gradient-to-r from-rose-300 via-zinc-400 to-emerald-400"
                style={{
                  left: `${bearPos}%`,
                  width: `${Math.max(4, bullPos - bearPos)}%`,
                }}
              />
              {/* 0% benchmark tick */}
              <div
                className="absolute top-1.5 h-4 w-px bg-zinc-400"
                style={{ left: `${zeroPos}%` }}
                title="0% break-even"
              />
              {/* Bear dot */}
              <div
                className="absolute top-2 h-3.5 w-3.5 -translate-x-1/2 rounded-full border-2 border-white bg-rose-600 shadow-sm"
                style={{ left: `${bearPos}%` }}
              />
              {/* Base dot */}
              <div
                className="absolute top-2 h-3.5 w-3.5 -translate-x-1/2 rounded-full border-2 border-white bg-zinc-900 shadow-sm"
                style={{ left: `${basePos}%` }}
              />
              {/* Bull dot */}
              <div
                className="absolute top-2 h-3.5 w-3.5 -translate-x-1/2 rounded-full border-2 border-white bg-emerald-600 shadow-sm"
                style={{ left: `${bullPos}%` }}
              />
            </div>

            <div className="mt-1 grid grid-cols-3 gap-2 text-center">
              <div className="rounded-lg bg-rose-50/60 px-2 py-1.5">
                <div className="text-[11px] text-rose-800">Downside</div>
                <div className="text-xs font-semibold tabular-nums text-rose-700">
                  {formatSignedPct(forecast.bear_case_return_pct)}
                </div>
              </div>
              <div className="rounded-lg bg-[#F8F7F4] px-2 py-1.5">
                <div className="text-[11px] text-zinc-600">Typical</div>
                <div className="text-xs font-semibold tabular-nums text-zinc-900">
                  {formatSignedPct(forecast.base_case_return_pct)}
                </div>
              </div>
              <div className="rounded-lg bg-emerald-50/60 px-2 py-1.5">
                <div className="text-[11px] text-emerald-800">Best case</div>
                <div className="text-xs font-semibold tabular-nums text-emerald-700">
                  {formatSignedPct(forecast.bull_case_return_pct)}
                </div>
              </div>
            </div>
          </div>

          {/* Stock vs NIFTY & Volatility Visual Bars */}
          <div className="mt-5 grid gap-4 border-t border-[#F0EFEA] pt-4 sm:grid-cols-2">
            <div>
              <div className="mb-2 text-[11px] font-medium text-zinc-600">
                Recent Move vs NIFTY 50
              </div>
              <div className="space-y-1.5">
                {perfItems.map((item) => {
                  const barW = Math.max(4, (Math.abs(item.val) / maxAbsPerf) * 100);
                  const pos = item.val >= 0;
                  return (
                    <div key={item.label} className="text-[11px]">
                      <div className="flex justify-between text-zinc-600">
                        <span>{item.label}</span>
                        <span
                          className={`font-medium tabular-nums ${
                            pos ? "text-emerald-700" : "text-rose-700"
                          }`}
                        >
                          {formatSignedPct(item.val)}
                        </span>
                      </div>
                      <div className="mt-0.5 h-1.5 w-full overflow-hidden rounded-full bg-zinc-100">
                        <div
                          className={`h-full rounded-full ${
                            pos ? "bg-emerald-600" : "bg-rose-600"
                          }`}
                          style={{ width: `${barW}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div>
              <div className="mb-2 flex items-center justify-between text-[11px]">
                <span className="font-medium text-zinc-600">Price Swing Meter</span>
                <span className="font-medium text-zinc-800">{volLabel}</span>
              </div>
              <div className="relative h-2 w-full overflow-hidden rounded-full bg-gradient-to-r from-emerald-200 via-amber-200 to-rose-300">
                <div
                  className="absolute top-0 h-2 w-1.5 -translate-x-1/2 rounded-full bg-zinc-900"
                  style={{ left: `${volPct}%` }}
                />
              </div>
              <div className="mt-2 flex justify-between text-[11px] text-zinc-500 tabular-nums">
                <span>30D Volatility: {vol.toFixed(1)}%</span>
                <span>Beta: {snapshot.beta.toFixed(2)}x</span>
              </div>
              <p className="mt-1.5 text-[11px] leading-snug text-zinc-500">
                {snapshot.beta > 1.05
                  ? "Moves slightly sharper than the NIFTY 50 index."
                  : snapshot.beta < 0.85
                  ? "Typically steadier than the broader NIFTY 50."
                  : "Moves roughly in line with the NIFTY 50 index."}
              </p>
            </div>
          </div>
        </div>

        {/* Right: Key Reasons & Triggers */}
        <div className="flex flex-col justify-between rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6 lg:col-span-7">
          <div>
            <h3 className="text-sm font-semibold text-zinc-900">
              Why the analysts landed here
            </h3>
            <ul className="mt-3 space-y-3">
              {forecast.key_drivers.map((claim, i) => renderDriver(claim, i))}
            </ul>
          </div>

          {forecast.invalidation_triggers.length > 0 && (
            <div className="mt-5 border-t border-[#F0EFEA] pt-4">
              <div className="text-xs font-semibold text-zinc-700">
                What would change this view
              </div>
              <ul className="mt-2 space-y-1 text-xs leading-relaxed text-zinc-600">
                {forecast.invalidation_triggers.map((tr, idx) => (
                  <li key={idx}>• {tr}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
