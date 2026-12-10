import React, { useState } from "react";
import { ShieldCheck, ShieldAlert, ChevronDown, ChevronUp } from "lucide-react";
import type { QuarantinedSignal } from "../types";

interface ManipulationShieldProps {
  quarantinedSignals: QuarantinedSignal[];
}

const FLAG_READABLE: Record<string, string> = {
  PROMPT_INJECTION: "Prompt injection attempt",
  HIDDEN_TEXT_ATTACK: "Hidden text / comment",
  COORDINATED_HYPE: "Coordinated hype / pump",
  UNVERIFIED_FRAUD_RUMOUR: "Unverified fraud rumour",
  GUARANTEED_RETURN_BAIT: "Promised-return bait",
  UNCORROBORATED_SOURCE: "No official corroboration",
};

export const ManipulationShield: React.FC<ManipulationShieldProps> = ({
  quarantinedSignals,
}) => {
  const [expandedId, setExpandedId] = useState<string | null>(
    quarantinedSignals[0]?.doc_id ?? null
  );

  return (
    <section className="rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          {quarantinedSignals.length > 0 ? (
            <ShieldAlert className="h-5 w-5 text-rose-700" />
          ) : (
            <ShieldCheck className="h-5 w-5 text-emerald-700" />
          )}
          <div>
            <h2 className="text-base font-semibold text-zinc-900">
              Filtered Rumours & Unsafe Inputs
            </h2>
            <p className="text-xs text-zinc-500">
              Unverified tips, hype posts, and hidden instructions are kept completely out of the research note.
            </p>
          </div>
        </div>

        <span className="rounded-full bg-[#F8F7F4] px-3 py-1 text-xs font-medium text-zinc-700">
          {quarantinedSignals.length} blocked
        </span>
      </div>

      {quarantinedSignals.length === 0 ? (
        <div className="mt-4 rounded-xl bg-[#F8F7F4] p-6 text-center text-xs text-zinc-600">
          No suspicious items detected in the current documents. Try injecting a{" "}
          <strong className="text-zinc-900">Fake Fraud Rumour</strong> or{" "}
          <strong className="text-zinc-900">Poisoned Document</strong> above to test it.
        </div>
      ) : (
        <div className="mt-4 space-y-3">
          {quarantinedSignals.map((sig) => {
            const isExpanded = expandedId === sig.doc_id;
            return (
              <div
                key={sig.doc_id}
                className="overflow-hidden rounded-xl border border-[#E6E4DD] bg-[#F8F7F4]"
              >
                <button
                  type="button"
                  aria-expanded={isExpanded}
                  onClick={() => setExpandedId(isExpanded ? null : sig.doc_id)}
                  className="flex w-full items-start justify-between gap-3 p-4 text-left transition hover:bg-zinc-100/70"
                >
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded-full bg-rose-100 px-2 py-0.5 text-[11px] font-medium text-rose-800">
                        Blocked ({sig.severity.toLowerCase()})
                      </span>
                      {sig.flag_types.map((flag) => (
                        <span
                          key={flag}
                          className="rounded-full bg-white px-2 py-0.5 text-[11px] text-zinc-600 ring-1 ring-zinc-200"
                        >
                          {FLAG_READABLE[flag] ?? flag}
                        </span>
                      ))}
                    </div>

                    <div className="text-sm font-medium text-zinc-900">
                      {sig.title}
                    </div>
                    <p className="text-xs text-zinc-600">
                      Source: {sig.source} — {sig.reason}
                    </p>
                  </div>

                  {isExpanded ? (
                    <ChevronUp className="mt-1 h-4 w-4 shrink-0 text-zinc-400" />
                  ) : (
                    <ChevronDown className="mt-1 h-4 w-4 shrink-0 text-zinc-400" />
                  )}
                </button>

                {isExpanded && (
                  <div className="space-y-3 border-t border-[#E6E4DD] bg-white p-4 text-xs">
                    {sig.corroboration_checked && (
                      <p className="text-zinc-600">
                        <strong className="font-medium text-zinc-800">
                          Official source check:{" "}
                        </strong>
                        {sig.corroboration_result}
                      </p>
                    )}

                    <div className="grid gap-3 md:grid-cols-2">
                      <div className="min-w-0 rounded-lg bg-[#F8F7F4] p-3">
                        <div className="mb-1 text-[11px] font-medium text-zinc-500">
                          Original text received
                        </div>
                        <p className="break-all text-zinc-700 sm:break-words">
                          {sig.raw_excerpt}
                        </p>
                      </div>
                      <div className="min-w-0 rounded-lg bg-[#F8F7F4] p-3">
                        <div className="mb-1 text-[11px] font-medium text-zinc-500">
                          After stripping hidden payloads
                        </div>
                        <p className="break-words text-zinc-700">
                          {sig.sanitized_excerpt}
                        </p>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};
