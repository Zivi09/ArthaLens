import React, { useState } from "react";
import { ChevronDown, ChevronUp, ExternalLink } from "lucide-react";
import type { AgentStance, AgentTurn, Citation, Forecast } from "../types";
import { DebateVisuals } from "./DebateVisuals";

interface DebateArenaProps {
  debateTurns: AgentTurn[];
  forecast?: Forecast;
  onSelectCitation: (citation: Citation, claimText?: string) => void;
}

const STANCE_META: Record<
  AgentStance,
  { label: string; badge: string; bar: string; hex: string }
> = {
  BULLISH: {
    label: "Optimistic",
    badge: "bg-emerald-50 text-emerald-800 border-emerald-200",
    bar: "bg-emerald-600",
    hex: "#15803d",
  },
  BEARISH: {
    label: "Skeptical",
    badge: "bg-rose-50 text-rose-800 border-rose-200",
    bar: "bg-rose-600",
    hex: "#b91c1c",
  },
  CAUTIOUS: {
    label: "Cautious",
    badge: "bg-amber-50 text-amber-800 border-amber-200",
    bar: "bg-amber-500",
    hex: "#d97706",
  },
  NEUTRAL: {
    label: "Balanced",
    badge: "bg-zinc-100 text-zinc-700 border-zinc-200",
    bar: "bg-zinc-500",
    hex: "#71717a",
  },
  JUDGE_SYNTHESIS: {
    label: "Final Verdict",
    badge: "bg-zinc-900 text-white border-zinc-900",
    bar: "bg-zinc-900",
    hex: "#18181b",
  },
};

export const DebateArena: React.FC<DebateArenaProps> = ({
  debateTurns,
  forecast,
  onSelectCitation,
}) => {
  const [expandedEvidence, setExpandedEvidence] = useState<Record<string, boolean>>({});
  const judge = debateTurns.find((t) => t.stance === "JUDGE_SYNTHESIS");
  const analysts = debateTurns.filter((t) => t.stance !== "JUDGE_SYNTHESIS");

  const toggleEvidence = (agentName: string) => {
    setExpandedEvidence((prev) => ({
      ...prev,
      [agentName]: !prev[agentName],
    }));
  };

  const stanceCounts = {
    optimistic: analysts.filter((a) => a.stance === "BULLISH").length,
    balanced: analysts.filter((a) => a.stance === "NEUTRAL").length,
    cautious: analysts.filter((a) => a.stance === "CAUTIOUS").length,
    skeptical: analysts.filter((a) => a.stance === "BEARISH").length,
  };
  const totalAnalysts = Math.max(1, analysts.length);

  const renderCard = (turn: AgentTurn, isJudge = false) => {
    const meta = STANCE_META[turn.stance] ?? STANCE_META.NEUTRAL;
    const confPct = Math.round(
      turn.confidence <= 1 ? turn.confidence * 100 : turn.confidence
    );
    const hasExtraClaims = turn.thesis_points.length > 1;
    const showAllClaims = isJudge || Boolean(expandedEvidence[turn.agent_name]);
    const visibleClaims = showAllClaims
      ? turn.thesis_points
      : turn.thesis_points.slice(0, 1);

    return (
      <article
        key={turn.agent_name}
        className={`rounded-2xl border p-4 sm:p-5 ${
          isJudge
            ? "border-zinc-300 bg-white shadow-sm lg:col-span-2"
            : "border-[#E6E4DD] bg-white"
        }`}
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-zinc-900">
              {turn.agent_name}
            </h3>
            <p className="text-xs text-zinc-500">{turn.role}</p>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-xs tabular-nums text-zinc-500">
              {confPct}% conviction
            </span>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${meta.badge}`}
            >
              {meta.label}
            </span>
          </div>
        </div>

        <div className={isJudge ? "mt-3 grid gap-5 lg:grid-cols-12" : "mt-3"}>
          <div className={isJudge ? "lg:col-span-7" : ""}>
            {/* Takeaway first for quick human reading */}
            <p className="rounded-xl bg-[#F8F7F4] p-3.5 text-sm leading-relaxed text-zinc-800">
              {turn.rebuttal}
            </p>

            {/* Supporting Cited Points */}
            <div className="mt-3 space-y-2.5">
              {visibleClaims.map((claim, idx) => (
                <div
                  key={claim.claim_id}
                  className="border-l-2 border-[#E6E4DD] pl-3 text-xs leading-relaxed text-zinc-600"
                >
                  <p>{claim.text}</p>
                  {claim.citations.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {claim.citations.map((cit, cIdx) => (
                        <button
                          key={`${cit.doc_id}-${cit.passage_id}-${cIdx}`}
                          type="button"
                          onClick={() => onSelectCitation(cit, claim.text)}
                          className="inline-flex max-w-full items-center gap-1 rounded-md border border-[#E6E4DD] bg-[#F8F7F4] px-2 py-1 text-left text-[11px] font-medium text-zinc-600 transition hover:border-zinc-400 hover:text-zinc-900 sm:py-0.5"
                        >
                          <span className="break-words">
                            Source {idx + 1}: {cit.source_title}
                          </span>
                          <ExternalLink className="h-2.5 w-2.5 shrink-0 opacity-70" />
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}

              {hasExtraClaims && !isJudge && (
                <button
                  type="button"
                  onClick={() => toggleEvidence(turn.agent_name)}
                  className="inline-flex items-center gap-1 pt-1 text-[11px] font-medium text-zinc-500 hover:text-zinc-900"
                >
                  {showAllClaims ? (
                    <>
                      Hide extra evidence <ChevronUp className="h-3 w-3" />
                    </>
                  ) : (
                    <>
                      Show {turn.thesis_points.length - 1} more cited point
                      {turn.thesis_points.length - 1 > 1 ? "s" : ""}{" "}
                      <ChevronDown className="h-3 w-3" />
                    </>
                  )}
                </button>
              )}
            </div>
          </div>

          {isJudge && (
            <div className="lg:col-span-5">
              <DebateVisuals
                debateTurns={debateTurns}
                judgeTurn={turn}
                forecast={forecast}
                stanceMeta={STANCE_META}
              />
            </div>
          )}
        </div>
      </article>
    );
  };

  return (
    <section className="space-y-4">
      {/* Visual Debate Overview: Vote Split + Conviction Comparison Chart */}
      <div className="rounded-2xl border border-[#E6E4DD] bg-white p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-zinc-900">
              How the Analysts Voted
            </h2>
            <p className="text-xs text-zinc-500">
              Visual breakdown of each analyst’s stance and conviction before the Judge formed the final call.
            </p>
          </div>

          <div className="flex flex-wrap gap-3 text-xs text-zinc-600">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-emerald-600" />
              Optimistic ({stanceCounts.optimistic})
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-zinc-500" />
              Balanced ({stanceCounts.balanced})
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-amber-500" />
              Cautious ({stanceCounts.cautious})
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-rose-600" />
              Skeptical ({stanceCounts.skeptical})
            </span>
          </div>
        </div>

        {/* Stacked Vote Balance Bar */}
        <div className="mt-3 flex h-2.5 w-full overflow-hidden rounded-full bg-zinc-100">
          {stanceCounts.optimistic > 0 && (
            <div
              className="bg-emerald-600"
              style={{ width: `${(stanceCounts.optimistic / totalAnalysts) * 100}%` }}
            />
          )}
          {stanceCounts.balanced > 0 && (
            <div
              className="bg-zinc-500"
              style={{ width: `${(stanceCounts.balanced / totalAnalysts) * 100}%` }}
            />
          )}
          {stanceCounts.cautious > 0 && (
            <div
              className="bg-amber-500"
              style={{ width: `${(stanceCounts.cautious / totalAnalysts) * 100}%` }}
            />
          )}
          {stanceCounts.skeptical > 0 && (
            <div
              className="bg-rose-600"
              style={{ width: `${(stanceCounts.skeptical / totalAnalysts) * 100}%` }}
            />
          )}
        </div>

        {/* Side-by-side Conviction Bars for all 5 Agents */}
        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {debateTurns.map((turn) => {
            const meta = STANCE_META[turn.stance] ?? STANCE_META.NEUTRAL;
            const confPct = Math.round(
              turn.confidence <= 1 ? turn.confidence * 100 : turn.confidence
            );
            return (
              <div
                key={turn.agent_name}
                className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3"
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate text-xs font-semibold text-zinc-900">
                    {turn.agent_name}
                  </span>
                </div>
                <div className="mt-1 flex items-center justify-between text-[11px] text-zinc-500">
                  <span>{meta.label}</span>
                  <span className="font-semibold tabular-nums text-zinc-800">
                    {confPct}%
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-zinc-200">
                  <div
                    className={`h-full rounded-full ${meta.bar}`}
                    style={{ width: `${Math.min(100, Math.max(0, confPct))}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Debate Cards */}
      <div className="grid gap-4 lg:grid-cols-2">
        {judge && renderCard(judge, true)}
        {analysts.map((turn) => renderCard(turn, false))}
      </div>
    </section>
  );
};
