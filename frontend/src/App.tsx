import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, FileCheck2, Loader2, RefreshCw, Search } from "lucide-react";
import {
  DEFAULT_STOCKS,
  buildFallbackPresets,
  fetchHealth,
  fetchPresets,
  fetchStocks,
  injectShock,
  runAnalysis,
  searchStocks,
} from "./api";
import type {
  AnalysisResponse,
  Citation,
  HealthResponse,
  InvestorProfile,
  ShockInjectionRequest,
  ShockPresetOption,
  StockListItem,
} from "./types";
import { formatTimestamp } from "./utils/format";
import { GuardrailsBanner } from "./components/GuardrailsBanner";
import { JudgeShockPanel } from "./components/JudgeShockPanel";
import { ForecastCard } from "./components/ForecastCard";
import { DebateArena } from "./components/DebateArena";
import { CitationDrawer } from "./components/CitationDrawer";
import { ManipulationShield } from "./components/ManipulationShield";
import { PortfolioRiskPanel } from "./components/PortfolioRiskPanel";
import { PlainExplainer } from "./components/PlainExplainer";

type ActiveTab = "summary" | "debate" | "safety" | "portfolio";

export function App() {
  const [stocks, setStocks] = useState<StockListItem[]>(DEFAULT_STOCKS);
  const [selectedTicker, setSelectedTicker] = useState<string>("RELIANCE.NS");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [searchOpen, setSearchOpen] = useState<boolean>(false);
  const [searchResults, setSearchResults] = useState<StockListItem[]>(DEFAULT_STOCKS);
  const searchBoxRef = useRef<HTMLDivElement | null>(null);
  const [timeframeWeeks, setTimeframeWeeks] = useState<number>(4);
  const [riskProfile, setRiskProfile] = useState<InvestorProfile>("BALANCED");
  const [presets, setPresets] = useState<ShockPresetOption[]>(() =>
    buildFallbackPresets("RELIANCE.NS")
  );
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [isAnalyzing, setIsAnalyzing] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("summary");

  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);
  const [selectedClaimText, setSelectedClaimText] = useState<string | null>(null);

  const loadAnalysis = useCallback(
    async (
      ticker: string,
      weeks: number,
      profile: InvestorProfile,
      forceRefresh = false
    ) => {
      setIsAnalyzing(true);
      setErrorMsg(null);
      try {
        const res = await runAnalysis({
          ticker,
          timeframe_weeks: weeks,
          capital_inr: 1_000_000,
          risk_profile: profile,
          injected_items: [],
          force_refresh: forceRefresh,
        });
        setAnalysis(res);
      } catch (err) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : "Could not reach the research server."
        );
      } finally {
        setIsAnalyzing(false);
      }
    },
    []
  );

  useEffect(() => {
    const pingHealth = () => {
      fetchHealth()
        .then(setHealth)
        .catch(() => setHealth({ status: "offline" }));
    };

    pingHealth();
    const keepAliveTimer = window.setInterval(pingHealth, 9 * 60 * 1000);

    fetchStocks()
      .then((list) => {
        if (list.length > 0) {
          setStocks(list);
          setSearchResults(list);
        }
      })
      .catch(() => {});

    return () => window.clearInterval(keepAliveTimer);
  }, []);

  useEffect(() => {
    const onClickOutside = (e: MouseEvent) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  useEffect(() => {
    if (!searchOpen) return;
    const q = searchQuery.trim();
    const localMatches = q
      ? stocks.filter((st) =>
          `${st.ticker} ${st.company_name} ${st.sector}`
            .toLowerCase()
            .includes(q.toLowerCase())
        )
      : stocks;
    setSearchResults(localMatches);

    if (q.length < 2) return;
    const timer = window.setTimeout(() => {
      searchStocks(q)
        .then((remote) => {
          if (remote.length > 0) setSearchResults(remote);
        })
        .catch(() => {});
    }, 200);
    return () => window.clearTimeout(timer);
  }, [searchQuery, searchOpen, stocks]);

  const handleSelectStock = (ticker: string) => {
    const clean = ticker.trim().toUpperCase();
    if (!clean) return;
    const normalized = clean.includes(".") || clean.startsWith("^") ? clean : `${clean}.NS`;
    setSelectedTicker(normalized);
    setSearchQuery("");
    setSearchOpen(false);
  };

  useEffect(() => {
    fetchPresets(selectedTicker).then(setPresets);
    loadAnalysis(selectedTicker, timeframeWeeks, riskProfile, false);
  }, [selectedTicker, timeframeWeeks, riskProfile, loadAnalysis]);

  const handleInjectShock = async (payload: ShockInjectionRequest) => {
    setIsAnalyzing(true);
    setErrorMsg(null);
    try {
      const res = await injectShock({ ...payload, risk_profile: riskProfile });
      setAnalysis(res);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : "Could not test this market shock right now."
      );
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleOpenCitation = (citation: Citation, claimText?: string) => {
    setSelectedCitation(citation);
    setSelectedClaimText(claimText ?? null);
    setDrawerOpen(true);
  };

  const handleOpenAuditDrawer = () => {
    if (!selectedCitation && analysis?.forecast.key_drivers[0]?.citations[0]) {
      setSelectedCitation(analysis.forecast.key_drivers[0].citations[0]);
      setSelectedClaimText(analysis.forecast.key_drivers[0].text);
    }
    setDrawerOpen(true);
  };

  const quarantinedCount = analysis?.quarantined_signals.length ?? 0;

  const tabs: { id: ActiveTab; label: string; count?: number }[] = [
    { id: "summary", label: "Summary" },
    { id: "debate", label: "Analyst Debate", count: analysis?.debate_turns.length },
    { id: "safety", label: "Safety & Shocks", count: quarantinedCount },
    { id: "portfolio", label: "Paper Portfolio" },
  ];

  return (
    <div className="min-h-screen bg-[#F8F7F4] text-zinc-900">
      <GuardrailsBanner guardrails={analysis?.guardrails} />

      {/* Clean Header */}
      <header className="border-b border-[#E6E4DD] bg-white">
        <div className="mx-auto flex max-w-[1440px] flex-col gap-3 px-4 py-3.5 sm:px-6 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" />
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
            {/* Searchable Company Combobox */}
            <div ref={searchBoxRef} className="relative w-full sm:w-auto sm:min-w-[310px]">
              <div className="flex items-center gap-1.5 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-2.5 py-2 sm:py-1.5 focus-within:border-zinc-500 focus-within:bg-white">
                <Search className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                <input
                  type="text"
                  aria-label="Search any NSE company or symbol"
                  disabled={isAnalyzing}
                  value={
                    searchOpen
                      ? searchQuery
                      : (() => {
                          const match =
                            stocks.find((s) => s.ticker === selectedTicker) ??
                            searchResults.find((s) => s.ticker === selectedTicker);
                          return match
                            ? `${match.company_name.replace(" (Direct NSE Lookup)", "")} (${match.ticker.replace(".NS", "")})`
                            : analysis?.snapshot.company_name && analysis.ticker === selectedTicker
                            ? `${analysis.snapshot.company_name} (${selectedTicker.replace(".NS", "")})`
                            : selectedTicker.replace(".NS", "");
                        })()
                  }
                  onFocus={() => {
                    setSearchQuery("");
                    setSearchResults(stocks);
                    setSearchOpen(true);
                  }}
                  onChange={(e) => {
                    setSearchQuery(e.target.value);
                    if (!searchOpen) setSearchOpen(true);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      if (searchResults.length > 0) {
                        handleSelectStock(searchResults[0].ticker);
                      } else if (searchQuery.trim()) {
                        handleSelectStock(searchQuery);
                      }
                    } else if (e.key === "Escape") {
                      setSearchOpen(false);
                    }
                  }}
                  placeholder="Search company or NSE symbol (e.g. Zomato, SBI)..."
                  className="w-full bg-transparent text-sm font-medium text-zinc-900 placeholder-zinc-400 focus:outline-none sm:text-xs"
                />
                <button
                  type="button"
                  aria-label="Toggle stock list"
                  onClick={() => setSearchOpen((v) => !v)}
                  className="text-zinc-400 hover:text-zinc-700"
                >
                  <ChevronDown className="h-3.5 w-3.5" />
                </button>
              </div>

              {searchOpen && (
                <div className="absolute left-0 right-0 top-full z-50 mt-1 max-h-72 overflow-y-auto rounded-xl border border-[#E6E4DD] bg-white py-1 shadow-lg">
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
                        onClick={() => handleSelectStock(st.ticker)}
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
              onChange={(e) => setTimeframeWeeks(Number(e.target.value))}
              className="flex-1 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-2.5 py-2 text-sm font-medium text-zinc-900 focus:border-zinc-500 focus:outline-none sm:flex-none sm:py-1.5 sm:text-xs"
            >
              <option value={4}>4 weeks</option>
              <option value={8}>8 weeks</option>
              <option value={12}>12 weeks</option>
            </select>

            {analysis && (
              <button
                type="button"
                onClick={handleOpenAuditDrawer}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-[#E6E4DD] bg-white px-2.5 py-2 text-xs font-medium text-zinc-700 hover:bg-[#F8F7F4] sm:flex-none sm:py-1.5"
              >
                <FileCheck2 className="h-3.5 w-3.5 text-emerald-700" />
                <span>
                  {analysis.citation_audit.citation_accuracy_pct.toFixed(0)}% cited
                </span>
              </button>
            )}

            <button
              type="button"
              disabled={isAnalyzing}
              onClick={() => loadAnalysis(selectedTicker, timeframeWeeks, riskProfile, true)}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-zinc-900 px-3 py-2 text-xs font-medium text-white transition hover:bg-zinc-800 disabled:opacity-50 sm:flex-none sm:py-1.5"
            >
              {isAnalyzing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RefreshCw className="h-3.5 w-3.5" />
              )}
              Refresh
            </button>
          </div>
        </div>

        {/* Clean 4-Tab Bar */}
        {analysis && (
          <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6">
            <nav className="no-scrollbar flex w-full gap-3.5 overflow-x-auto sm:w-auto sm:gap-5" aria-label="Sections">
              {tabs.map((tab) => {
                const isActive = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setActiveTab(tab.id)}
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

      {/* Main Content */}
      <main className="mx-auto max-w-[1440px] space-y-5 px-4 py-5 sm:px-6">
        {errorMsg && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900">
            <span>
              {errorMsg} (Make sure the backend is running on port 8000.)
            </span>
            <button
              type="button"
              onClick={() => loadAnalysis(selectedTicker, timeframeWeeks, riskProfile, true)}
              className="rounded-lg bg-rose-900 px-3 py-1 font-medium text-white hover:bg-rose-800"
            >
              Try again
            </button>
          </div>
        )}

        {isAnalyzing && analysis && (
          <div className="flex items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-950">
            <div className="flex items-center gap-2.5">
              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-amber-700" />
              <span>
                Fetching live market data &amp; running 5-agent research for{" "}
                <strong>{selectedTicker}</strong>
                {analysis.ticker !== selectedTicker && (
                  <>
                    {" "}
                    — preview below is still from{" "}
                    <strong>{analysis.snapshot.company_name} ({analysis.ticker})</strong>{" "}
                    until the new data loads.
                  </>
                )}
              </span>
            </div>
          </div>
        )}

        {isAnalyzing && !analysis && (
          <div className="space-y-5">
            <div className="flex items-center gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-950">
              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-amber-700" />
              <span>
                Fetching live market data &amp; running 5-agent research for{" "}
                <strong>{selectedTicker}</strong>...
              </span>
            </div>

            {/* Dimmed skeleton preview matching the live Summary layout */}
            <div className="pointer-events-none space-y-4 opacity-50">
              <div className="rounded-2xl border border-[#E6E4DD] bg-white p-5 sm:p-6">
                <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                  <div className="space-y-2.5">
                    <div className="h-3.5 w-44 animate-pulse rounded bg-zinc-200" />
                    <div className="h-7 w-72 animate-pulse rounded bg-zinc-200" />
                    <div className="h-3 w-64 animate-pulse rounded bg-zinc-100" />
                  </div>
                  <div className="space-y-2 sm:text-right">
                    <div className="h-8 w-32 animate-pulse rounded bg-zinc-200 sm:ml-auto" />
                    <div className="flex gap-2 sm:justify-end">
                      <div className="h-6 w-16 animate-pulse rounded bg-zinc-100" />
                      <div className="h-6 w-16 animate-pulse rounded bg-zinc-100" />
                      <div className="h-6 w-16 animate-pulse rounded bg-zinc-100" />
                    </div>
                  </div>
                </div>
              </div>

              <div className="grid gap-4 lg:grid-cols-12">
                <div className="space-y-4 rounded-2xl border border-[#E6E4DD] bg-white p-5 sm:p-6 lg:col-span-5">
                  <div className="flex justify-between">
                    <div className="h-4 w-24 animate-pulse rounded bg-zinc-100" />
                    <div className="h-5 w-24 animate-pulse rounded-full bg-zinc-100" />
                  </div>
                  <div className="flex items-center gap-4">
                    <div className="h-20 w-32 animate-pulse rounded-xl bg-zinc-100" />
                    <div className="space-y-2">
                      <div className="h-4 w-36 animate-pulse rounded bg-zinc-200" />
                      <div className="h-3 w-28 animate-pulse rounded bg-zinc-100" />
                    </div>
                  </div>
                  <div className="h-20 w-full animate-pulse rounded-xl bg-zinc-100" />
                </div>

                <div className="space-y-3 rounded-2xl border border-[#E6E4DD] bg-white p-5 sm:p-6 lg:col-span-7">
                  <div className="h-4 w-44 animate-pulse rounded bg-zinc-200" />
                  <div className="h-14 w-full animate-pulse rounded-lg bg-zinc-100" />
                  <div className="h-14 w-full animate-pulse rounded-lg bg-zinc-100" />
                  <div className="h-14 w-full animate-pulse rounded-lg bg-zinc-100" />
                </div>
              </div>

              <div className="space-y-3 rounded-2xl border border-[#E6E4DD] bg-white p-5 sm:p-6">
                <div className="h-4 w-32 animate-pulse rounded bg-zinc-200" />
                <div className="h-16 w-full animate-pulse rounded-lg bg-zinc-100" />
              </div>
            </div>
          </div>
        )}

        {analysis && activeTab === "summary" && (
          <div
            className={`space-y-5 transition-opacity ${
              isAnalyzing && analysis.ticker !== selectedTicker
                ? "pointer-events-none opacity-45"
                : "opacity-100"
            }`}
          >
            <ForecastCard
              snapshot={analysis.snapshot}
              forecast={analysis.forecast}
              shockApplied={analysis.shock_applied ?? null}
              onSelectCitation={handleOpenCitation}
            />

            <PlainExplainer
              plainLanguage={analysis.plain_language}
              ticker={analysis.ticker}
            />

            <JudgeShockPanel
              ticker={selectedTicker}
              presets={presets}
              isAnalyzing={isAnalyzing}
              shockApplied={analysis.shock_applied ?? null}
              shockDeltaNote={analysis.forecast.shock_delta_note}
              onInjectShock={handleInjectShock}
              onResetBaseline={() => loadAnalysis(selectedTicker, timeframeWeeks, riskProfile, true)}
              compact
            />
          </div>
        )}

        {analysis && activeTab === "debate" && (
          <div
            className={`transition-opacity ${
              isAnalyzing && analysis.ticker !== selectedTicker
                ? "pointer-events-none opacity-45"
                : "opacity-100"
            }`}
          >
            <DebateArena
              debateTurns={analysis.debate_turns}
              forecast={analysis.forecast}
              onSelectCitation={handleOpenCitation}
            />
          </div>
        )}

        {analysis && activeTab === "safety" && (
          <div
            className={`space-y-5 transition-opacity ${
              isAnalyzing && analysis.ticker !== selectedTicker
                ? "pointer-events-none opacity-45"
                : "opacity-100"
            }`}
          >
            <JudgeShockPanel
              ticker={selectedTicker}
              presets={presets}
              isAnalyzing={isAnalyzing}
              shockApplied={analysis.shock_applied ?? null}
              shockDeltaNote={analysis.forecast.shock_delta_note}
              onInjectShock={handleInjectShock}
              onResetBaseline={() => loadAnalysis(selectedTicker, timeframeWeeks, riskProfile, true)}
            />

            <ManipulationShield
              quarantinedSignals={analysis.quarantined_signals}
            />
          </div>
        )}

        {analysis && activeTab === "portfolio" && (
          <div
            className={`transition-opacity ${
              isAnalyzing && analysis.ticker !== selectedTicker
                ? "pointer-events-none opacity-45"
                : "opacity-100"
            }`}
          >
            <PortfolioRiskPanel
              portfolio={analysis.portfolio}
              riskProfile={riskProfile}
              onChangeRiskProfile={setRiskProfile}
              isAnalyzing={isAnalyzing}
            />
          </div>
        )}
      </main>

      {analysis && (
        <CitationDrawer
          isOpen={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          selectedCitation={selectedCitation}
          selectedClaimText={selectedClaimText}
          trustedDocuments={analysis.trusted_documents}
          citationAudit={analysis.citation_audit}
          onSelectCitation={handleOpenCitation}
        />
      )}

      {analysis && (
        <footer className="mt-10 border-t border-[#E6E4DD] bg-[#F2F0EA]/70 sm:mt-12">
          <div className="mx-auto max-w-[1440px] space-y-2.5 px-4 py-5 text-xs text-zinc-600 sm:space-y-3 sm:px-6 sm:py-6">
            <p className="leading-relaxed text-zinc-700">{analysis.guardrails.sebi_disclaimer}</p>
            <p className="leading-relaxed text-zinc-500">{analysis.guardrails.risk_disclosure}</p>
          </div>
        </footer>
      )}
    </div>
  );
}

export default App;
