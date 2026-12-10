import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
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
import { GuardrailsBanner } from "./components/GuardrailsBanner";
import { JudgeShockPanel } from "./components/JudgeShockPanel";
import { ForecastCard } from "./components/ForecastCard";
import { DebateArena } from "./components/DebateArena";
import { CitationDrawer } from "./components/CitationDrawer";
import { ManipulationShield } from "./components/ManipulationShield";
import { PortfolioRiskPanel } from "./components/PortfolioRiskPanel";
import { PlainExplainer } from "./components/PlainExplainer";
import { LoadingSkeleton } from "./components/LoadingSkeleton";
import { HeaderBar, type ActiveTab } from "./components/HeaderBar";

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
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-zinc-900 focus:px-3 focus:py-2 focus:text-xs focus:font-medium focus:text-white"
      >
        Skip to main content
      </a>

      <GuardrailsBanner guardrails={analysis?.guardrails} />

      <HeaderBar
        health={health}
        analysis={analysis}
        selectedTicker={selectedTicker}
        stocks={stocks}
        searchResults={searchResults}
        searchQuery={searchQuery}
        searchOpen={searchOpen}
        searchBoxRef={searchBoxRef}
        timeframeWeeks={timeframeWeeks}
        isAnalyzing={isAnalyzing}
        activeTab={activeTab}
        tabs={tabs}
        onSearchQueryChange={setSearchQuery}
        onSearchOpenChange={(open) => {
          if (open) setSearchResults(stocks);
          setSearchOpen(open);
        }}
        onSelectStock={handleSelectStock}
        onTimeframeChange={setTimeframeWeeks}
        onOpenAuditDrawer={handleOpenAuditDrawer}
        onRefresh={() => loadAnalysis(selectedTicker, timeframeWeeks, riskProfile, true)}
        onTabChange={setActiveTab}
      />

      {/* Main Content */}
      <main id="main-content" className="mx-auto max-w-[1440px] space-y-5 px-4 py-5 sm:px-6">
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

        {isAnalyzing && !analysis && <LoadingSkeleton ticker={selectedTicker} />}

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
