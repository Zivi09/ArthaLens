import React, { useState } from "react";
import { ShieldCheck, ChevronDown, ChevronUp } from "lucide-react";
import type { GuardrailsReport } from "../types";

interface GuardrailsBannerProps {
  guardrails?: GuardrailsReport | null;
}

export const GuardrailsBanner: React.FC<GuardrailsBannerProps> = ({ guardrails }) => {
  const [expanded, setExpanded] = useState(false);
  const blockedCount = guardrails?.blocked_phrases_count ?? 0;
  const violations = guardrails?.violations_found ?? [];

  return (
    <div className="border-b border-[#E6E4DD] bg-[#F2F0EA]">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-4 py-1 text-[11px] leading-tight text-zinc-500 sm:px-6">
        <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
          <span className="inline-flex items-center gap-1 font-medium text-zinc-700">
            <ShieldCheck className="h-3 w-3 text-emerald-700" />
            Educational only
          </span>
          <span className="text-zinc-400">·</span>
          <span>₹10L paper portfolio</span>
          <span className="hidden text-zinc-400 sm:inline">·</span>
          <span className="hidden sm:inline">Not SEBI advice</span>
        </div>

        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((prev) => !prev)}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium text-zinc-500 transition hover:bg-black/5 hover:text-zinc-900"
        >
          <span>
            Safety:{" "}
            <strong className="tabular-nums text-zinc-700">
              {blockedCount === 0 ? "Clean" : `${blockedCount} edited`}
            </strong>
          </span>
          {expanded ? (
            <ChevronUp className="h-3 w-3" />
          ) : (
            <ChevronDown className="h-3 w-3" />
          )}
        </button>
      </div>

      {expanded && (
        <div className="border-t border-[#E6E4DD] bg-white px-4 py-3 sm:px-6">
          <div className="mx-auto grid max-w-[1440px] gap-4 text-xs text-zinc-600 md:grid-cols-3">
            <div>
              <div className="mb-1 font-semibold text-zinc-900">Safety Checks</div>
              <ul className="space-y-1">
                <li>
                  Educational only:{" "}
                  <span className="font-medium text-emerald-700">
                    {(guardrails?.is_educational_only ?? true) ? "Yes" : "No"}
                  </span>
                </li>
                <li>
                  Paper trades only:{" "}
                  <span className="font-medium text-emerald-700">
                    {(guardrails?.paper_trades_only ?? true) ? "Yes" : "No"}
                  </span>
                </li>
                <li>
                  No promised returns:{" "}
                  <span className="font-medium text-emerald-700">
                    {(guardrails?.no_promised_returns ?? true) ? "Yes" : "No"}
                  </span>
                </li>
              </ul>
            </div>

            <div>
              <div className="mb-1 font-semibold text-zinc-900">
                Filtered Promises ({blockedCount})
              </div>
              {violations.length === 0 ? (
                <p>No guaranteed-return or pushy buy/sell phrasing found.</p>
              ) : (
                <ul className="max-h-24 space-y-1 overflow-y-auto text-amber-800">
                  {violations.map((v, idx) => (
                    <li key={idx}>• {v}</li>
                  ))}
                </ul>
              )}
            </div>

            <div>
              <div className="mb-1 font-semibold text-zinc-900">Disclosure</div>
              <p className="leading-relaxed">
                {guardrails?.sebi_disclaimer ??
                  "ArthaLens is an educational research prototype and is not a SEBI-registered investment adviser."}
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
