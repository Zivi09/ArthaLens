import React from "react";
import type { CostTelemetry, GuardrailsReport } from "../types";

interface TelemetryBarProps {
  telemetry: CostTelemetry;
  guardrails: GuardrailsReport;
  analysisId: string;
}

export const TelemetryBar: React.FC<TelemetryBarProps> = ({
  telemetry,
  guardrails,
  analysisId,
}) => {
  return (
    <footer className="mt-12 border-t border-[#E6E4DD] bg-[#F2F0EA]/70">
      <div className="mx-auto max-w-[1440px] space-y-3 px-4 py-6 text-xs text-zinc-600 sm:px-6">
        <p className="leading-relaxed text-zinc-700">{guardrails.sebi_disclaimer}</p>
        <p className="leading-relaxed text-zinc-500">{guardrails.risk_disclosure}</p>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E6E4DD] pt-3 text-[11px] text-zinc-500">
          <span>
            Engine: {telemetry.model_used} · {telemetry.latency_ms} ms · ₹
            {telemetry.estimated_cost_inr.toFixed(4)} est. cost ·{" "}
            {telemetry.cache_hits} cache hit{telemetry.cache_hits === 1 ? "" : "s"}
          </span>
          <span>Ref: {analysisId}</span>
        </div>
      </div>
    </footer>
  );
};
