import React, { useState } from "react";
import type { AgentStance, AgentTurn, Forecast } from "../types";
import { formatSignedPct } from "../utils/format";

interface DebateVisualsProps {
  debateTurns: AgentTurn[];
  judgeTurn: AgentTurn;
  forecast?: Forecast;
  stanceMeta: Record<
    AgentStance,
    { label: string; badge: string; bar: string; hex: string }
  >;
}

function shortAgentName(name: string): string {
  if (name.toLowerCase().includes("bull")) return "Bull";
  if (name.toLowerCase().includes("bear")) return "Bear";
  if (name.toLowerCase().includes("macro")) return "Macro";
  if (name.toLowerCase().includes("forensic")) return "Fact-Check";
  if (name.toLowerCase().includes("judge")) return "Judge";
  return name.split(" ")[0];
}

function shortAgentExplain(turn: AgentTurn, pct: number): string {
  const n = turn.agent_name.toLowerCase();
  if (n.includes("bull")) {
    return `Optimistic view (${pct}%): highlights growth drivers and upside catalysts.`;
  }
  if (n.includes("bear")) {
    return `Skeptical view (${pct}%): flags valuation, margin, or downside risks.`;
  }
  if (n.includes("macro")) {
    return `Macro & valuation (${pct}%): weighs RBI rates, sector trends, and multiples.`;
  }
  if (n.includes("forensic")) {
    return `Fact-checker (${pct}%): verifies source quality and blocks unverified noise.`;
  }
  return `Judge verdict (${pct}%): final probability after weighing all 4 analysts.`;
}

export const DebateVisuals: React.FC<DebateVisualsProps> = ({
  debateTurns,
  judgeTurn,
  forecast,
  stanceMeta,
}) => {
  const [hoveredAgent, setHoveredAgent] = useState<string | null>(null);

  const judgeConf = Math.round(
    judgeTurn.confidence <= 1 ? judgeTurn.confidence * 100 : judgeTurn.confidence
  );

  const bullRet = forecast?.bull_case_return_pct ?? 6;
  const baseRet = forecast?.base_case_return_pct ?? 2.5;
  const bearRet = forecast?.bear_case_return_pct ?? -3;
  const weeks = forecast?.timeframe_weeks ?? 4;

  const minY = Math.min(bearRet, -2) - 1;
  const maxY = Math.max(bullRet, 4) + 1;
  const ySpan = Math.max(1, maxY - minY);
  const mapY = (val: number) => 108 - ((val - minY) / ySpan) * 88;

  const y0 = mapY(0);
  const yBull = mapY(bullRet);
  const yBase = mapY(baseRet);
  const yBear = mapY(bearRet);

  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
      {/* Graph 1: Bull vs Bear vs Analysts Conviction Bar Chart */}
      <div className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3.5">
        <div className="mb-2 flex items-center justify-between text-[11px]">
          <span className="font-semibold text-zinc-800">
            Conviction Balance vs. Judge ({judgeConf}%)
          </span>
          <span className="text-zinc-500">0–100%</span>
        </div>

        <div className="relative space-y-2">
          {debateTurns.map((t) => {
            const meta = stanceMeta[t.stance] ?? stanceMeta.NEUTRAL;
            const pct = Math.round(t.confidence <= 1 ? t.confidence * 100 : t.confidence);
            const tip = shortAgentExplain(t, pct);
            const isHovered = hoveredAgent === t.agent_name;
            return (
              <div
                key={t.agent_name}
                tabIndex={0}
                onMouseEnter={() => setHoveredAgent(t.agent_name)}
                onMouseLeave={() => setHoveredAgent(null)}
                onFocus={() => setHoveredAgent(t.agent_name)}
                onBlur={() => setHoveredAgent(null)}
                onClick={() =>
                  setHoveredAgent((prev) =>
                    prev === t.agent_name ? null : t.agent_name
                  )
                }
                title={tip}
                className="group relative flex cursor-help items-center gap-2 rounded-md px-1 py-1 text-[11px] transition hover:bg-white/80 focus:outline-none sm:py-0.5"
              >
                <span className="w-16 shrink-0 truncate font-medium text-zinc-700 group-hover:text-zinc-950">
                  {shortAgentName(t.agent_name)}
                </span>
                <div className="relative h-2.5 flex-1 overflow-hidden rounded-full bg-white ring-1 ring-[#E6E4DD]">
                  <div
                    className="h-full rounded-full transition-all"
                    style={{
                      width: `${Math.min(100, Math.max(4, pct))}%`,
                      backgroundColor: meta.hex,
                    }}
                  />
                </div>
                <span className="w-8 shrink-0 text-right font-semibold tabular-nums text-zinc-800">
                  {pct}%
                </span>

                {isHovered && (
                  <div
                    role="tooltip"
                    className="pointer-events-none absolute -top-10 left-0 right-0 z-20 rounded-lg bg-zinc-900 px-2.5 py-1.5 text-[11px] leading-snug text-white shadow-md sm:left-16 sm:right-auto sm:max-w-[260px]"
                  >
                    {tip}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Graph 2: Judge Scenario Cone Chart (Week 0 -> Week N) */}
      {forecast && (
        <div className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3.5">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <span className="font-semibold text-zinc-800">
              {weeks}-Week Scenario Path
            </span>
            <div className="flex items-center gap-3 font-medium">
              <span className="inline-flex items-center gap-1 text-emerald-700">
                <span className="h-2 w-2 rounded-full bg-emerald-700" />
                Bull
              </span>
              <span className="inline-flex items-center gap-1 text-zinc-900">
                <span className="h-2 w-2 rounded-full bg-zinc-900" />
                Base
              </span>
              <span className="inline-flex items-center gap-1 text-rose-700">
                <span className="h-2 w-2 rounded-full bg-rose-700" />
                Bear
              </span>
            </div>
          </div>

          <svg
            viewBox="0 0 350 132"
            className="h-32 w-full"
            role="img"
            aria-label="Forecast scenario cone chart"
          >
            <line
              x1="34"
              y1={y0}
              x2="254"
              y2={y0}
              stroke="#a1a1aa"
              strokeWidth="1"
              strokeDasharray="3 3"
            />
            <text x="4" y={y0 + 3} fontSize="9" fill="#71717a">
              0%
            </text>

            <polygon
              points={`34,${y0} 254,${yBull} 254,${y0}`}
              fill="#15803d"
              fillOpacity="0.10"
            />
            <polygon
              points={`34,${y0} 254,${y0} 254,${yBear}`}
              fill="#b91c1c"
              fillOpacity="0.08"
            />

            <path
              d={`M 34 ${y0} Q 144 ${(y0 + yBear) / 2 + 4} 254 ${yBear}`}
              fill="none"
              stroke="#b91c1c"
              strokeWidth="2"
              strokeDasharray="4 3"
            />
            <path
              d={`M 34 ${y0} Q 144 ${(y0 + yBull) / 2 - 4} 254 ${yBull}`}
              fill="none"
              stroke="#15803d"
              strokeWidth="2"
              strokeDasharray="4 3"
            />
            <path
              d={`M 34 ${y0} Q 144 ${(y0 + yBase) / 2} 254 ${yBase}`}
              fill="none"
              stroke="#18181b"
              strokeWidth="2.5"
            />

            <circle cx="34" cy={y0} r="3.5" fill="#18181b" />
            <circle cx="254" cy={yBull} r="4" fill="#15803d" />
            <circle cx="254" cy={yBase} r="4" fill="#18181b" />
            <circle cx="254" cy={yBear} r="4" fill="#b91c1c" />

            <text x="262" y={yBull + 3} fontSize="10" fontWeight="600" fill="#15803d">
              Bull {formatSignedPct(bullRet, 1)}
            </text>
            <text x="262" y={yBase + 3} fontSize="10" fontWeight="600" fill="#18181b">
              Base {formatSignedPct(baseRet, 1)}
            </text>
            <text x="262" y={yBear + 3} fontSize="10" fontWeight="600" fill="#b91c1c">
              Bear {formatSignedPct(bearRet, 1)}
            </text>

            <text x="22" y="126" fontSize="9" fill="#71717a">
              Today
            </text>
            <text x="236" y="126" fontSize="9" fill="#71717a">
              Wk {weeks}
            </text>
          </svg>
        </div>
      )}
    </div>
  );
};
