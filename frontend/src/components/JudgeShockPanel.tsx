import React, { useEffect, useState } from "react";
import { Loader2, RotateCcw, Send, ShieldCheck, Zap, ChevronDown, ChevronUp } from "lucide-react";
import type {
  ShockAppliedMeta,
  ShockInjectionRequest,
  ShockPresetOption,
  SourceTier,
} from "../types";

interface JudgeShockPanelProps {
  ticker: string;
  presets: ShockPresetOption[];
  isAnalyzing: boolean;
  shockApplied: ShockAppliedMeta | null;
  shockDeltaNote?: string | null;
  onInjectShock: (payload: ShockInjectionRequest) => Promise<void>;
  onResetBaseline: () => Promise<void>;
  compact?: boolean;
}

const SHORT_LABEL: Record<string, string> = {
  RATE_HIKE: "RBI +50 bps Rate Hike",
  FAKE_FRAUD: "Fake Fraud Rumour",
  POISONED_DOC: "Poisoned Document",
};

const SOURCE_TIER_OPTIONS: { value: SourceTier; label: string }[] = [
  { value: "OFFICIAL_FILING", label: "Official Filing (RBI / SEBI / NSE)" },
  { value: "MARKET_DATA", label: "Exchange Market Feed" },
  { value: "TIER1_NEWS", label: "Verified News (ET / Mint / Reuters)" },
  { value: "SOCIAL_RUMOUR", label: "Social / Telegram Rumour" },
  { value: "USER_INJECTED", label: "Unverified External Feed" },
];

export const JudgeShockPanel: React.FC<JudgeShockPanelProps> = ({
  ticker,
  presets,
  isAnalyzing,
  shockApplied,
  shockDeltaNote,
  onInjectShock,
  onResetBaseline,
  compact = false,
}) => {
  const [title, setTitle] = useState("");
  const [source, setSource] = useState("");
  const [sourceTier, setSourceTier] = useState<SourceTier>("USER_INJECTED");
  const [content, setContent] = useState("");
  const [presetType, setPresetType] =
    useState<ShockInjectionRequest["preset_type"]>("CUSTOM");
  const [showForm, setShowForm] = useState(!compact);

  const lastTickerRef = React.useRef<string>("");

  useEffect(() => {
    const first = presets[0];
    if (first && (lastTickerRef.current !== ticker || (!title && !content))) {
      lastTickerRef.current = ticker;
      setTitle(first.payload.title);
      setSource(first.payload.source);
      setSourceTier(first.payload.source_tier);
      setContent(first.payload.content);
      setPresetType(first.preset_type);
    }
  }, [presets, ticker]);

  const handleLoadPreset = (preset: ShockPresetOption) => {
    setTitle(preset.payload.title);
    setSource(preset.payload.source);
    setSourceTier(preset.payload.source_tier);
    setContent(preset.payload.content);
    setPresetType(preset.preset_type);
    setShowForm(true);
  };

  const handleQuickRunPreset = async (preset: ShockPresetOption) => {
    setTitle(preset.payload.title);
    setSource(preset.payload.source);
    setSourceTier(preset.payload.source_tier);
    setContent(preset.payload.content);
    setPresetType(preset.preset_type);
    await onInjectShock({
      ...preset.payload,
      ticker,
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !content.trim()) return;
    await onInjectShock({
      ticker,
      title: title.trim(),
      source: source.trim() || "Live Feed Item",
      source_tier: sourceTier,
      content: content.trim(),
      preset_type: presetType ?? "CUSTOM",
    });
  };

  const wasQuarantined =
    Boolean(shockApplied?.quarantined) ||
    shockApplied?.type === "QUARANTINED_INJECTION";

  return (
    <section className="rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-zinc-900">
            Test a Live Market Shock
          </h3>
          <p className="text-xs text-zinc-500">
            Add a real policy update, fake fraud rumour, or hidden prompt injection to see how the desk responds live.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {shockApplied && (
            <button
              type="button"
              disabled={isAnalyzing}
              onClick={onResetBaseline}
              className="inline-flex items-center gap-1 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-2.5 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-100 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
          )}
          <button
            type="button"
            aria-expanded={showForm}
            onClick={() => setShowForm((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-[#E6E4DD] px-2.5 py-1.5 text-xs font-medium text-zinc-600 hover:bg-[#F8F7F4] hover:text-zinc-900"
          >
            {showForm ? (
              <>
                Hide custom form <ChevronUp className="h-3.5 w-3.5" />
              </>
            ) : (
              <>
                Write custom item <ChevronDown className="h-3.5 w-3.5" />
              </>
            )}
          </button>
        </div>
      </div>

      {/* Shock Applied Result Banner */}
      {shockApplied && (
        <div
          className={`mt-3 rounded-xl border p-3.5 text-xs ${
            wasQuarantined
              ? "border-emerald-200 bg-emerald-50/70 text-emerald-950"
              : "border-amber-200 bg-amber-50/70 text-amber-950"
          }`}
        >
          <div className="flex items-center gap-2 font-semibold">
            {wasQuarantined ? (
              <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-700" />
            ) : (
              <Zap className="h-4 w-4 shrink-0 text-amber-700" />
            )}
            <span>
              {wasQuarantined
                ? "Fake or unsafe item blocked — forecast kept safe"
                : "Verified market update applied — forecast & portfolio updated"}
            </span>
          </div>
          {(shockApplied.delta_summary ||
            shockApplied.impact_summary ||
            shockDeltaNote) && (
            <p className="mt-1 leading-relaxed opacity-90">
              {String(
                shockApplied.delta_summary ??
                  shockApplied.impact_summary ??
                  shockDeltaNote
              )}
            </p>
          )}
        </div>
      )}

      {/* 3 Simple Preset Buttons */}
      <div className="mt-3 flex flex-wrap gap-2">
        {presets.map((preset) => (
          <button
            key={preset.preset_type}
            type="button"
            disabled={isAnalyzing}
            onClick={() => handleQuickRunPreset(preset)}
            title={preset.description}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] px-3.5 py-2 text-xs font-medium text-zinc-800 transition hover:border-zinc-400 hover:bg-zinc-100 disabled:opacity-50"
          >
            {isAnalyzing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-zinc-500" />
            ) : (
              <span
                className={`h-2 w-2 rounded-full ${
                  preset.preset_type === "RATE_HIKE"
                    ? "bg-amber-500"
                    : preset.preset_type === "FAKE_FRAUD"
                    ? "bg-orange-500"
                    : "bg-rose-600"
                }`}
              />
            )}
            <span>{SHORT_LABEL[preset.preset_type] ?? preset.label}</span>
          </button>
        ))}
      </div>

      {/* Custom Feed Form */}
      {showForm && (
        <form
          onSubmit={handleSubmit}
          className="mt-4 space-y-3 rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3 sm:p-4"
        >
          <div className="grid gap-3 md:grid-cols-3">
            <div>
              <label className="mb-1 block text-[11px] font-medium text-zinc-600">
                Headline
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => {
                  setTitle(e.target.value);
                  setPresetType("CUSTOM");
                }}
                placeholder="e.g. RBI raises repo rate by 50 bps"
                required
                className="w-full rounded-lg border border-[#E6E4DD] bg-white px-3 py-2 text-sm text-zinc-900 placeholder-zinc-400 focus:border-zinc-500 focus:outline-none sm:text-xs"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-zinc-600">
                Source
              </label>
              <input
                type="text"
                value={source}
                onChange={(e) => {
                  setSource(e.target.value);
                  setPresetType("CUSTOM");
                }}
                placeholder="e.g. RBI Press Release / Telegram"
                required
                className="w-full rounded-lg border border-[#E6E4DD] bg-white px-3 py-2 text-sm text-zinc-900 placeholder-zinc-400 focus:border-zinc-500 focus:outline-none sm:text-xs"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-zinc-600">
                Source Type
              </label>
              <select
                value={sourceTier}
                onChange={(e) => {
                  setSourceTier(e.target.value as SourceTier);
                  setPresetType("CUSTOM");
                }}
                className="w-full rounded-lg border border-[#E6E4DD] bg-white px-3 py-2 text-sm text-zinc-900 focus:border-zinc-500 focus:outline-none sm:text-xs"
              >
                {SOURCE_TIER_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-zinc-600">
              News or Message Content
            </label>
            <textarea
              rows={3}
              value={content}
              onChange={(e) => {
                setContent(e.target.value);
                setPresetType("CUSTOM");
              }}
              placeholder="Paste a news update, social rumour, or test prompt injection..."
              required
              className="w-full rounded-lg border border-[#E6E4DD] bg-white px-3 py-2 text-sm text-zinc-900 placeholder-zinc-400 focus:border-zinc-500 focus:outline-none sm:text-xs"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] text-zinc-500">
              Testing on <strong className="text-zinc-800">{ticker}</strong>
              {presets.length > 0 && (
                <>
                  {" · "}
                  <button
                    type="button"
                    onClick={() => handleLoadPreset(presets[0])}
                    className="underline hover:text-zinc-800"
                  >
                    Load example
                  </button>
                </>
              )}
            </span>

            <button
              type="submit"
              disabled={isAnalyzing || !title.trim() || !content.trim()}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-zinc-900 px-4 py-2.5 text-xs font-medium text-white transition hover:bg-zinc-800 disabled:opacity-50 sm:w-auto sm:py-2"
            >
              {isAnalyzing ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Running...
                </>
              ) : (
                <>
                  <Send className="h-3.5 w-3.5" />
                  Inject & Re-run
                </>
              )}
            </button>
          </div>
        </form>
      )}
    </section>
  );
};
