import React from "react";
import { ChevronDown, FileCheck2, Loader2, RefreshCw, Search } from "lucide-react";
import type { AnalysisResponse, HealthResponse, StockListItem } from "../types";
import { formatTimestamp } from "../utils/format";

export type ActiveTab = "summary" | "debate" | "safety" | "portfolio";

interface HeaderBarProps {
  health: HealthResponse | null;
  analysis: AnalysisResponse | null;
  selectedTicker: string;
  stocks: StockListItem[];
  searchResults: StockListItem[];
  searchQuery: string;
  searchOpen: boolean;
  searchBoxRef: React.RefObject<HTMLDivElement>;
  timeframeWeeks: number;
  isAnalyzing: boolean;
  activeTab: ActiveTab;
  tabs: { id: ActiveTab; label: string; count?: number }[];
  onSearchQueryChange: (val: string) => void;
  onSearchOpenChange: (open: boolean) => void;
  onSelectStock: (ticker: string) => void;
  onTimeframeChange: (weeks: number) => void;
  onOpenAuditDrawer: () => void;
  onRefresh: () => void;
  onTabChange: (tab: ActiveTab) => void;
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  health,
  analysis,
  selectedTicker,
  stocks,
  searchResults,
  searchQuery,
  searchOpen,
  searchBoxRef,
  timeframeWeeks,
  isAnalyzing,
  activeTab,
  tabs,
  onSearchQueryChange,
  onSearchOpenChange,
  onSelectStock,
  onTimeframeChange,
  onOpenAuditDrawer,
  onRefresh,
  onTabChange,
}) => {
  const displayValue = (() => {
    if (searchOpen) return searchQuery;
    const match =
      stocks.find((s) => s.ticker === selectedTicker) ??
      searchResults.find((s) => s.ticker === selectedTicker);
    if (match) {
      return `${match.company_name.replace(" (Direct NSE Lookup)", "")} (${match.ticker.replace(".NS", "")})`;
    }
    if (analysis?.snapshot.company_name && analysis.ticker === selectedTicker) {
      return `${analysis.snapshot.company_name} (${selectedTicker.replace(".NS", "")})`;
    }
    return selectedTicker.replace(".NS", "");
  })();

  return (
    <header className="border-b border-[#E6E4DD] bg-white">
      <div className="mx-auto flex max-w-[1440px] flex-col gap-3 px-4 py-3.5 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" aria-hidden="true" />
            <h1 className="text-lg font-semibold tracking-tight text-zinc-900">
              ArthaLens
            </h1>
            <span className="text-xs text-zinc-400">·</span>
            <span className="text-xs text-zinc-500">
              {health?.status === "offline" ? "Server offline" : "NSE India"}
            </span>
          </div>
          <p className="mt-0.5 text-xs text-zinc-500">
            Simple, fact-checked stock research for everyday Indian investors
          </p>
        </div>

        {/* Simple Controls */}
        <div className="flex w-full flex-wrap items-center gap-2 lg:w-auto lg:flex-nowrap">
          <div ref={searchBoxRef} className="relative w-full sm:w-auto sm:min-w-[310px]">
            <div className="flex items-center gap-1.5 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-2.5 py-2 focus-within:border-zinc-500 focus-within:bg-white sm:py-1.5">
              <Search className="h-3.5 w-3.5 shrink-0 text-zinc-400" aria-hidden="true" />
              <input
                type="text"
                role="combobox"
                aria-label="Search any NSE company or symbol"
                aria-haspopup="listbox"
                aria-expanded={searchOpen}
                disabled={isAnalyzing}
                value={displayValue}
                onFocus={() => {
                  onSearchQueryChange("");
                  onSearchOpenChange(true);
                }}
                onChange={(e) => {
                  onSearchQueryChange(e.target.value);
                  if (!searchOpen) onSearchOpenChange(true);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    if (searchResults.length > 0) {
                      onSelectStock(searchResults[0].ticker);
                    } else if (searchQuery.trim()) {
                      onSelectStock(searchQuery);
                    }
                  } else if (e.key === "Escape") {
                    onSearchOpenChange(false);
                  }
                }}
                placeholder="Search company or NSE symbol (e.g. Zomato, SBI)..."
                className="w-full bg-transparent text-sm font-medium text-zinc-900 placeholder-zinc-400 focus:outline-none sm:text-xs"
              />
              <button
                type="button"
                aria-label="Toggle stock list"
                aria-expanded={searchOpen}
                onClick={() => onSearchOpenChange(!searchOpen)}
                className="text-zinc-400 hover:text-zinc-700"
              >
                <ChevronDown className="h-3.5 w-3.5" />
              </button>
            </div>

            {searchOpen && (
              <div
                role="listbox"
                aria-label="Matching NSE stocks"
                className="absolute left-0 right-0 top-full z-50 mt-1 max-h-72 overflow-y-auto rounded-xl border border-[#E6E4DD] bg-white py-1 shadow-lg"
              >
                {searchResults.length === 0 ? (
                  <div className="px-3 py-2 text-xs text-zinc-500">
                    Press Enter to analyze{" "}
                    <strong className="text-zinc-900">
                      {searchQuery.trim().toUpperCase()}.NS
                    </strong>
                  </div>
                ) : (
                  searchResults.map((st) => (
                    <button
                      key={st.ticker}
                      type="button"
                      role="option"
                      aria-selected={st.ticker === selectedTicker}
                      onClick={() => onSelectStock(st.ticker)}
                      className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition hover:bg-[#F8F7F4] ${
                        st.ticker === selectedTicker ? "bg-[#F8F7F4] font-semibold" : ""
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="truncate text-zinc-900">{st.company_name}</div>
                        <div className="text-[11px] text-zinc-500">{st.sector}</div>
                      </div>
                      <span className="shrink-0 rounded bg-[#F2F0EA] px-1.5 py-0.5 font-mono text-[10px] font-medium text-zinc-700">
                        {st.ticker.replace(".NS", "")}
                      </span>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>

          <select
            aria-label="Forecast Horizon"
            value={timeframeWeeks}
            disabled={isAnalyzing}
            onChange={(e) => onTimeframeChange(Number(e.target.value))}
            className="flex-1 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-2.5 py-2 text-sm font-medium text-zinc-900 focus:border-zinc-500 focus:outline-none sm:flex-none sm:py-1.5 sm:text-xs"
          >
            <option value={4}>4 weeks</option>
            <option value={8}>8 weeks</option>
            <option value={12}>12 weeks</option>
          </select>

          {analysis && (
            <button
              type="button"
              onClick={onOpenAuditDrawer}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-[#E6E4DD] bg-white px-2.5 py-2 text-xs font-medium text-zinc-700 hover:bg-[#F8F7F4] sm:flex-none sm:py-1.5"
            >
              <FileCheck2 className="h-3.5 w-3.5 text-emerald-700" aria-hidden="true" />
              <span>
                {analysis.citation_audit.citation_accuracy_pct.toFixed(0)}% cited
              </span>
            </button>
          )}

          <button
            type="button"
            disabled={isAnalyzing}
            onClick={onRefresh}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-2 text-xs font-medium text-white transition hover:bg-zinc-800 disabled:opacity-50 sm:flex-none sm:py-1.5"
          >
            {isAnalyzing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Refresh
          </button>
        </div>
      </div>

      {/* Clean 4-Tab Bar */}
      {analysis && (
        <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6">
          <nav
            className="no-scrollbar flex w-full gap-3.5 overflow-x-auto sm:w-auto sm:gap-5"
            aria-label="Sections"
            role="tablist"
          >
            {tabs.map((tab) => {
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => onTabChange(tab.id)}
                  className={`inline-flex shrink-0 items-center gap-1.5 border-b-2 py-2.5 text-xs font-medium transition ${
                    isActive
                      ? "border-zinc-900 text-zinc-900"
                      : "border-transparent text-zinc-500 hover:text-zinc-900"
                  }`}
                >
                  <span>{tab.label}</span>
                  {tab.count !== undefined && tab.count > 0 && (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold ${
                        tab.id === "safety"
                          ? "bg-rose-100 text-rose-800"
                          : "bg-zinc-100 text-zinc-700"
                      }`}
                    >
                      {tab.count}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          <span className="hidden text-[11px] text-zinc-400 sm:inline">
            Updated {formatTimestamp(analysis.generated_at)}
          </span>
        </div>
      )}
    </header>
  );
};
