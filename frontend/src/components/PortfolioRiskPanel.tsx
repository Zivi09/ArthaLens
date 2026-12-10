import React, { useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import type { InvestorProfile, PortfolioState, StressTestScenario } from "../types";
import { formatINR, formatPct, formatSignedPct } from "../utils/format";

interface PortfolioRiskPanelProps {
  portfolio: PortfolioState;
  riskProfile?: InvestorProfile;
  onChangeRiskProfile?: (profile: InvestorProfile) => void;
  isAnalyzing?: boolean;
}

const PROFILES: { id: InvestorProfile; label: string; hint: string }[] = [
  { id: "CAUTIOUS", label: "Cautious", hint: "Max 12% stock · 20% cash" },
  { id: "BALANCED", label: "Balanced", hint: "Max 20% stock · 10% cash" },
  { id: "ADVENTUROUS", label: "Adventurous", hint: "Max 25% stock · 5% cash" },
];

export const PortfolioRiskPanel: React.FC<PortfolioRiskPanelProps> = ({
  portfolio,
  riskProfile = portfolio.risk_profile ?? "BALANCED",
  onChangeRiskProfile,
  isAnalyzing = false,
}) => {
  const [selectedScenarioId, setSelectedScenarioId] = useState<string>(
    portfolio.stress_tests[0]?.scenario_id ?? ""
  );

  const totalInvested = portfolio.total_capital_inr - portfolio.cash_inr;
  const activeScenario: StressTestScenario | undefined =
    portfolio.stress_tests.find((s) => s.scenario_id === selectedScenarioId) ??
    portfolio.stress_tests[0];

  const sectorEntries = Object.entries(portfolio.sector_exposures).sort(
    (a, b) => b[1] - a[1]
  );

  return (
    <section className="space-y-5">
      <div className="rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="w-full sm:w-auto">
            <div className="flex flex-wrap items-center gap-3">
              <h2 className="text-base font-semibold text-zinc-900">
                Sample Paper Portfolio
              </h2>
              {onChangeRiskProfile && (
                <div
                  className="grid w-full grid-cols-3 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-0.5 text-xs sm:inline-flex sm:w-auto"
                  role="group"
                  aria-label="Investor risk profile"
                >
                  {PROFILES.map((prof) => {
                    const active = riskProfile === prof.id;
                    return (
                      <button
                        key={prof.id}
                        type="button"
                        disabled={isAnalyzing}
                        title={prof.hint}
                        onClick={() => onChangeRiskProfile(prof.id)}
                        className={`rounded-md px-2.5 py-1.5 font-medium transition disabled:opacity-50 sm:py-1 ${
                          active
                            ? "bg-white text-zinc-900 shadow-sm"
                            : "text-zinc-500 hover:text-zinc-900"
                        }`}
                      >
                        {prof.label}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
            <p className="mt-1 text-xs text-zinc-500">
              Simulated ₹10,00,000 portfolio ({riskProfile.toLowerCase()} profile: max {portfolio.limits.max_position_pct}% stock, {portfolio.limits.max_sector_pct}% sector, min {portfolio.limits.min_cash_buffer_pct}% cash) — no real money or broker connection.
            </p>
          </div>

          <div className="grid w-full grid-cols-3 gap-2 text-left sm:flex sm:w-auto sm:flex-wrap sm:gap-5 sm:text-right">
            <div>
              <div className="text-[11px] text-zinc-500">Total Capital</div>
              <div className="text-sm font-semibold tabular-nums text-zinc-900">
                {formatINR(portfolio.total_capital_inr)}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-zinc-500">Invested</div>
              <div className="text-sm font-semibold tabular-nums text-zinc-900">
                {formatINR(totalInvested)} ({formatPct(100 - portfolio.cash_pct)})
              </div>
            </div>
            <div>
              <div className="text-[11px] text-zinc-500">Cash Cushion</div>
              <div className="text-sm font-semibold tabular-nums text-emerald-700">
                {formatINR(portfolio.cash_inr)} ({formatPct(portfolio.cash_pct)})
              </div>
            </div>
          </div>
        </div>

        {/* Mobile Holdings Cards */}
        <div className="mt-5 space-y-2.5 md:hidden">
          {portfolio.positions.map((pos) => (
            <div
              key={pos.ticker}
              className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4]/60 p-3.5 text-xs"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="truncate font-semibold text-zinc-900">
                    {pos.company_name}
                  </div>
                  <div className="text-[11px] text-zinc-500">
                    {pos.ticker} · {pos.sector}
                  </div>
                </div>
                <span className="shrink-0 rounded-full bg-white px-2 py-0.5 font-semibold tabular-nums text-zinc-900 ring-1 ring-[#E6E4DD]">
                  {formatPct(pos.weight_pct)}
                </span>
              </div>
              <div className="mt-2.5 grid grid-cols-3 gap-2 border-t border-[#E6E4DD] pt-2 tabular-nums">
                <div>
                  <div className="text-[10px] text-zinc-500">Amount</div>
                  <div className="font-medium text-zinc-900">
                    {formatINR(pos.allocated_inr)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-zinc-500">
                    {pos.shares.toLocaleString("en-IN")} sh @
                  </div>
                  <div className="font-medium text-zinc-800">
                    {formatINR(pos.current_price, 2)}
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-[10px] text-zinc-500">Stop-Loss</div>
                  <div className="font-medium text-rose-700">
                    -{Math.abs(pos.stop_loss_pct).toFixed(1)}%
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Desktop Holdings Table */}
        <div className="mt-5 hidden overflow-x-auto rounded-xl border border-[#E6E4DD] md:block">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#E6E4DD] bg-[#F8F7F4] text-[11px] font-medium text-zinc-500">
              <tr>
                <th className="px-3.5 py-2.5">Stock</th>
                <th className="px-3.5 py-2.5">Sector</th>
                <th className="px-3.5 py-2.5 text-right">Shares</th>
                <th className="px-3.5 py-2.5 text-right">Price</th>
                <th className="px-3.5 py-2.5 text-right">Amount</th>
                <th className="px-3.5 py-2.5 text-right">Weight</th>
                <th className="px-3.5 py-2.5 text-right">Stop-Loss</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F0EFEA]">
              {portfolio.positions.map((pos) => (
                <tr key={pos.ticker} className="hover:bg-[#F8F7F4]/60">
                  <td className="px-3.5 py-3">
                    <div className="font-medium text-zinc-900">
                      {pos.company_name}
                    </div>
                    <div className="text-[11px] text-zinc-500">{pos.ticker}</div>
                  </td>
                  <td className="px-3.5 py-3 text-zinc-600">{pos.sector}</td>
                  <td className="px-3.5 py-3 text-right tabular-nums text-zinc-800">
                    {pos.shares.toLocaleString("en-IN")}
                  </td>
                  <td className="px-3.5 py-3 text-right tabular-nums text-zinc-800">
                    {formatINR(pos.current_price, 2)}
                  </td>
                  <td className="px-3.5 py-3 text-right font-medium tabular-nums text-zinc-900">
                    {formatINR(pos.allocated_inr)}
                  </td>
                  <td className="px-3.5 py-3 text-right font-medium tabular-nums text-zinc-900">
                    {formatPct(pos.weight_pct)}
                  </td>
                  <td className="px-3.5 py-3 text-right tabular-nums text-rose-700">
                    -{Math.abs(pos.stop_loss_pct).toFixed(1)}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Sector Balance & Safety Rules */}
        <div className="mt-5 grid gap-5 md:grid-cols-2">
          <div className="rounded-xl bg-[#F8F7F4] p-4">
            <h3 className="mb-3 text-xs font-semibold text-zinc-800">
              Sector Mix (Max {portfolio.limits.max_sector_pct}% in one sector)
            </h3>
            <div className="space-y-2.5">
              {sectorEntries.map(([sector, pct]) => {
                const overLimit = pct > portfolio.limits.max_sector_pct;
                const widthPct = Math.min(100, (pct / 45) * 100);
                return (
                  <div key={sector}>
                    <div className="mb-1 flex justify-between text-xs">
                      <span className="text-zinc-700">{sector}</span>
                      <span
                        className={`font-medium tabular-nums ${
                          overLimit ? "text-rose-700" : "text-zinc-900"
                        }`}
                      >
                        {formatPct(pct)}
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-200">
                      <div
                        className={`h-full rounded-full ${
                          overLimit ? "bg-rose-600" : "bg-zinc-800"
                        }`}
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-xl bg-[#F8F7F4] p-4">
            <h3 className="mb-3 text-xs font-semibold text-zinc-800">
              Risk Safety Rules
            </h3>
            <div className="space-y-2">
              {portfolio.limit_checks.map((chk, idx) => {
                const passed =
                  typeof chk.passed === "boolean"
                    ? chk.passed
                    : String(chk.status ?? "").toUpperCase() !== "FAIL";
                const label =
                  (chk.name as string) ??
                  (chk.rule as string) ??
                  `Safety Rule ${idx + 1}`;
                return (
                  <div
                    key={idx}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white px-3 py-2 text-xs ring-1 ring-[#E6E4DD] sm:flex-nowrap sm:gap-3"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      {passed ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
                      ) : (
                        <XCircle className="h-4 w-4 shrink-0 text-rose-700" />
                      )}
                      <span className="font-medium text-zinc-800">{label}</span>
                    </div>
                    <span className="shrink-0 tabular-nums text-zinc-500">
                      {(chk.actual_value ?? chk.actual) !== undefined
                        ? `${String(chk.actual_value ?? chk.actual)}${chk.unit ? String(chk.unit) : ""}`
                        : ""}{" "}
                      {chk.limit !== undefined ? `(${String(chk.limit)})` : ""}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Stress Tests */}
      <div className="rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6">
        <h3 className="text-base font-semibold text-zinc-900">
          What If Markets Drop? (Stress Tests)
        </h3>
        <p className="text-xs text-zinc-500">
          Select a scenario to see how much the portfolio could lose and how cash & stop-losses protect it.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {portfolio.stress_tests.map((sc) => {
            const isSelected = activeScenario?.scenario_id === sc.scenario_id;
            return (
              <button
                key={sc.scenario_id}
                type="button"
                aria-pressed={isSelected}
                onClick={() => setSelectedScenarioId(sc.scenario_id)}
                className={`rounded-xl border p-4 text-left transition ${
                  isSelected
                    ? "border-zinc-900 bg-[#F8F7F4]"
                    : "border-[#E6E4DD] bg-white hover:bg-[#F8F7F4]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="text-xs font-semibold text-zinc-900">
                    {sc.name}
                  </span>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                      sc.breaches_drawdown_limit
                        ? "bg-rose-100 text-rose-800"
                        : "bg-emerald-50 text-emerald-800"
                    }`}
                  >
                    {sc.breaches_drawdown_limit ? "Over cap" : "Safe"}
                  </span>
                </div>

                <div className="mt-3 text-lg font-semibold tabular-nums text-rose-700">
                  {formatSignedPct(sc.portfolio_impact_pct, 2)}
                </div>
                <div className="text-[11px] text-zinc-500">
                  Estimated impact (cap: -{portfolio.limits.max_portfolio_drawdown_pct}%)
                </div>
              </button>
            );
          })}
        </div>

        {activeScenario && (
          <div className="mt-4 rounded-xl bg-[#F8F7F4] p-4 text-xs leading-relaxed text-zinc-700">
            <p>
              <strong className="font-semibold text-zinc-900">
                {activeScenario.name}:{" "}
              </strong>
              {activeScenario.description}
            </p>
            <p className="mt-2">
              <strong className="font-semibold text-zinc-900">Protection plan: </strong>
              {activeScenario.mitigation_action}
            </p>
          </div>
        )}
      </div>
    </section>
  );
};
