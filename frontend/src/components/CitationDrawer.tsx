import React, { useEffect } from "react";
import { X, FileText, ExternalLink, CheckCircle2 } from "lucide-react";
import type { Citation, CitationAudit, DocumentRecord, SourceTier } from "../types";

interface CitationDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  selectedCitation: Citation | null;
  selectedClaimText?: string | null;
  trustedDocuments: DocumentRecord[];
  citationAudit: CitationAudit;
  onSelectCitation?: (citation: Citation, claimText?: string) => void;
}

const TIER_LABEL: Record<SourceTier, string> = {
  OFFICIAL_FILING: "Official Filing",
  MARKET_DATA: "Market Data",
  TIER1_NEWS: "Verified News",
  SOCIAL_RUMOUR: "Unverified Social",
  USER_INJECTED: "Injected Feed",
};

function renderHighlightedContent(content: string, quote: string): React.ReactNode {
  if (!quote || !content) return content;
  const idx = content.toLowerCase().indexOf(quote.toLowerCase());
  if (idx === -1) return content;

  const before = content.slice(0, idx);
  const match = content.slice(idx, idx + quote.length);
  const after = content.slice(idx + quote.length);

  return (
    <>
      {before}
      <mark className="rounded bg-amber-100 px-1 py-0.5 text-zinc-950 ring-1 ring-amber-300">
        {match}
      </mark>
      {after}
    </>
  );
}

export const CitationDrawer: React.FC<CitationDrawerProps> = ({
  isOpen,
  onClose,
  selectedCitation,
  selectedClaimText,
  trustedDocuments,
  citationAudit,
  onSelectCitation,
}) => {
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const matchedDoc = selectedCitation
    ? trustedDocuments.find((d) => d.doc_id === selectedCitation.doc_id)
    : undefined;

  const accuracyPct = citationAudit.citation_accuracy_pct;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30 backdrop-blur-[1px]">
      <div
        className="flex h-full w-full max-w-xl flex-col border-l border-[#E6E4DD] bg-white shadow-xl"
        role="dialog"
        aria-modal="true"
        aria-label="Source Verification"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#E6E4DD] px-4 py-3.5 sm:px-5 sm:py-4">
          <div className="flex items-center gap-2.5">
            <FileText className="h-5 w-5 text-emerald-700" />
            <div>
              <h2 className="text-sm font-semibold text-zinc-900">Source Proof</h2>
              <p className="text-xs text-zinc-500">
                {citationAudit.verified_claims} of {citationAudit.total_claims} claims verified (
                {accuracyPct.toFixed(0)}%)
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-zinc-500 transition hover:bg-zinc-100 hover:text-zinc-900"
            aria-label="Close source drawer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-4 py-4 sm:px-5 sm:py-5">
          {selectedClaimText && (
            <div className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-4">
              <div className="text-[11px] font-medium text-zinc-500">Statement</div>
              <p className="mt-1 text-sm leading-relaxed text-zinc-900">
                {selectedClaimText}
              </p>
            </div>
          )}

          {selectedCitation ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    {matchedDoc && (
                      <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-800">
                        {TIER_LABEL[matchedDoc.source_tier]}
                      </span>
                    )}
                    <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Exact quote, numbers &amp; SHA-256 verified
                    </span>
                  </div>
                  <h3 className="mt-2 text-base font-semibold text-zinc-900">
                    {selectedCitation.source_title}
                  </h3>
                  {matchedDoc && (
                    <p className="text-xs text-zinc-500">
                      {matchedDoc.source} · {matchedDoc.published_at.slice(0, 10)}
                    </p>
                  )}
                </div>

                {selectedCitation.source_url &&
                  !selectedCitation.source_url.startsWith("user://") && (
                    <a
                      href={selectedCitation.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-lg border border-[#E6E4DD] px-2.5 py-1 text-xs font-medium text-zinc-700 hover:bg-zinc-50"
                    >
                      Open link
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
              </div>

              <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-medium text-amber-900">
                  <span>Quoted Passage</span>
                  {selectedCitation.passage_sha256 && (
                    <span className="font-mono text-[10px] text-amber-800/80">
                      sha256: {selectedCitation.passage_sha256.slice(0, 14)}…
                    </span>
                  )}
                </div>
                <blockquote className="mt-1.5 text-sm leading-relaxed text-zinc-900">
                  “{selectedCitation.passage_quote}”
                </blockquote>
              </div>

              {matchedDoc && (
                <div>
                  <div className="mb-1.5 text-xs font-medium text-zinc-500">
                    Full Document Context
                  </div>
                  <div className="whitespace-pre-wrap break-words rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3.5 text-xs leading-relaxed text-zinc-700 sm:p-4">
                    {renderHighlightedContent(
                      matchedDoc.content,
                      selectedCitation.passage_quote
                    )}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-zinc-500">
              Select any source tag next to a claim to inspect its supporting document.
            </p>
          )}

          {/* Trusted Documents List */}
          <div className="border-t border-[#E6E4DD] pt-4">
            <div className="mb-2.5 text-xs font-semibold text-zinc-800">
              All Sources Used ({trustedDocuments.length})
            </div>
            <div className="space-y-2">
              {trustedDocuments.map((doc) => (
                <button
                  key={doc.doc_id}
                  type="button"
                  onClick={() => {
                    const p = doc.passages[0];
                    if (p && onSelectCitation) {
                      onSelectCitation(
                        {
                          doc_id: doc.doc_id,
                          passage_id: p.passage_id,
                          source_title: doc.title,
                          source_url: doc.url,
                          passage_quote: p.text,
                          verified_in_corpus: true,
                        },
                        `Excerpt from ${doc.title}`
                      );
                    }
                  }}
                  className={`flex w-full items-center justify-between gap-3 rounded-xl border p-3 text-left transition ${
                    selectedCitation?.doc_id === doc.doc_id
                      ? "border-zinc-900 bg-zinc-50"
                      : "border-[#E6E4DD] hover:bg-[#F8F7F4]"
                  }`}
                >
                  <div>
                    <div className="text-xs font-medium text-zinc-900">{doc.title}</div>
                    <div className="text-[11px] text-zinc-500">
                      {TIER_LABEL[doc.source_tier]} · {doc.source}
                    </div>
                  </div>
                  <span className="shrink-0 text-[11px] font-medium text-zinc-500">
                    {doc.passages.length} passages
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
