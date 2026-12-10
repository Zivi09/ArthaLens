import React, { useEffect, useState } from "react";
import { Volume2, Square, ChevronDown, ChevronUp } from "lucide-react";
import type { PlainLanguageSummary } from "../types";

interface PlainExplainerProps {
  plainLanguage: PlainLanguageSummary;
  ticker: string;
}

export const PlainExplainer: React.FC<PlainExplainerProps> = ({
  plainLanguage,
  ticker,
}) => {
  const [lang, setLang] = useState<"en" | "hi">("en");
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [speechError, setSpeechError] = useState<string | null>(null);
  const [showGlossary, setShowGlossary] = useState(false);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [selectedVoiceURI, setSelectedVoiceURI] = useState<string>("");

  const speechSupported =
    typeof window !== "undefined" && "speechSynthesis" in window;

  const scoreVoice = (v: SpeechSynthesisVoice, targetLang: "en" | "hi"): number => {
    const name = v.name.toLowerCase();
    const vLang = v.lang.toLowerCase();
    if (targetLang === "hi" && !vLang.startsWith("hi")) return -100;
    if (targetLang === "en" && !vLang.startsWith("en")) return -100;

    let score = 0;
    if (name.includes("natural") || name.includes("online")) score += 50;
    if (name.includes("google")) score += 40;
    if (name.includes("neerja") || name.includes("prabhat") || name.includes("aria") || name.includes("jenny") || name.includes("sonia") || name.includes("samantha")) score += 25;
    if (targetLang === "en" && (vLang === "en-in" || vLang === "en-gb" || vLang === "en-us")) score += 10;
    // Deprioritize legacy robotic Windows SAPI voices
    if (name.includes("ravi") || name.includes("heera") || name.includes("david") || name.includes("zira") || name.includes("mark")) score -= 20;
    return score;
  };

  useEffect(() => {
    if (!speechSupported) return;
    const syncVoices = () => {
      const list = window.speechSynthesis.getVoices();
      if (list.length > 0) setVoices(list);
    };
    syncVoices();
    window.speechSynthesis.addEventListener?.("voiceschanged", syncVoices);
    return () => {
      window.speechSynthesis.removeEventListener?.("voiceschanged", syncVoices);
    };
  }, [speechSupported]);

  const matchingVoices = voices
    .filter((v) =>
      lang === "hi"
        ? v.lang.toLowerCase().startsWith("hi")
        : v.lang.toLowerCase().startsWith("en")
    )
    .sort((a, b) => scoreVoice(b, lang) - scoreVoice(a, lang));

  useEffect(() => {
    if (matchingVoices.length > 0) {
      setSelectedVoiceURI((prev) =>
        matchingVoices.some((v) => v.voiceURI === prev)
          ? prev
          : matchingVoices[0].voiceURI
      );
    } else {
      setSelectedVoiceURI("");
    }
  }, [lang, voices.length]);

  const stopSpeech = () => {
    if (speechSupported) {
      window.speechSynthesis.cancel();
    }
    setIsSpeaking(false);
  };

  useEffect(() => {
    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  useEffect(() => {
    stopSpeech();
  }, [lang, ticker, plainLanguage.tldr_english]);

  const handleToggleSpeech = () => {
    setSpeechError(null);
    if (!speechSupported) {
      setSpeechError("Audio playback is not supported in this browser.");
      return;
    }

    if (isSpeaking) {
      stopSpeech();
      return;
    }

    const textToSpeak =
      lang === "hi" ? plainLanguage.tldr_hindi : plainLanguage.tldr_english;

    const utterance = new SpeechSynthesisUtterance(textToSpeak);
    const chosenVoice =
      matchingVoices.find((v) => v.voiceURI === selectedVoiceURI) ??
      matchingVoices[0];

    if (chosenVoice) {
      utterance.voice = chosenVoice;
      utterance.lang = chosenVoice.lang;
    } else {
      utterance.lang = lang === "hi" ? "hi-IN" : "en-GB";
    }
    utterance.rate = lang === "hi" ? 0.95 : 0.98;
    utterance.pitch = 1.0;

    utterance.onend = () => setIsSpeaking(false);
    utterance.onerror = () => {
      setIsSpeaking(false);
      setSpeechError("Could not play audio on this device.");
    };

    window.speechSynthesis.cancel();
    setIsSpeaking(true);
    window.speechSynthesis.speak(utterance);
  };

  return (
    <section className="rounded-2xl border border-[#E6E4DD] bg-white p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-zinc-900">
            In Plain Words
          </h3>
          <p className="text-xs text-zinc-500">
            Written simply for first-time investors — no finance jargon
          </p>
        </div>

        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
          <div
            className="inline-flex rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-0.5 text-xs"
            role="group"
            aria-label="Language"
          >
            <button
              type="button"
              aria-pressed={lang === "en"}
              onClick={() => setLang("en")}
              className={`rounded-md px-3 py-1 font-medium transition ${
                lang === "en"
                  ? "bg-white text-zinc-900 shadow-sm"
                  : "text-zinc-500 hover:text-zinc-900"
              }`}
            >
              English
            </button>
            <button
              type="button"
              aria-pressed={lang === "hi"}
              onClick={() => setLang("hi")}
              className={`rounded-md px-3 py-1 font-medium transition ${
                lang === "hi"
                  ? "bg-white text-zinc-900 shadow-sm"
                  : "text-zinc-500 hover:text-zinc-900"
              }`}
            >
              हिन्दी
            </button>
          </div>

          {matchingVoices.length > 1 && (
            <select
              aria-label="Voice"
              value={selectedVoiceURI}
              onChange={(e) => {
                stopSpeech();
                setSelectedVoiceURI(e.target.value);
              }}
              className="min-w-0 flex-1 truncate rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-2.5 py-2 text-sm text-zinc-700 focus:border-zinc-500 focus:outline-none sm:flex-none sm:max-w-[180px] sm:py-1.5 sm:text-xs"
            >
              {matchingVoices.slice(0, 8).map((v) => (
                <option key={v.voiceURI} value={v.voiceURI}>
                  {v.name.replace(/Microsoft |Google /g, "").replace(/ Online \(Natural\)/g, " (Natural)")}
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={handleToggleSpeech}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
              isSpeaking
                ? "border-rose-200 bg-rose-50 text-rose-800"
                : "border-[#E6E4DD] bg-white text-zinc-700 hover:bg-[#F8F7F4]"
            }`}
          >
            {isSpeaking ? (
              <>
                <Square className="h-3 w-3 fill-current" />
                Stop
              </>
            ) : (
              <>
                <Volume2 className="h-3.5 w-3.5" />
                {lang === "hi" ? "सुनें" : "Listen"}
              </>
            )}
          </button>
        </div>
      </div>

      {speechError && (
        <p className="mt-2 text-xs text-rose-700">{speechError}</p>
      )}

      <p
        className={`mt-4 text-[15px] leading-relaxed text-zinc-800 ${
          lang === "hi" ? "font-normal" : ""
        }`}
      >
        {lang === "hi" ? plainLanguage.tldr_hindi : plainLanguage.tldr_english}
      </p>

      {/* What could go wrong */}
      <div className="mt-5 rounded-xl bg-[#F8F7F4] p-4">
        <div className="text-xs font-semibold text-zinc-800">
          Things to keep in mind before deciding
        </div>
        <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-zinc-600">
          {plainLanguage.what_could_go_wrong.map((item, idx) => (
            <li key={idx}>• {item}</li>
          ))}
        </ul>
      </div>

      {/* Collapsible beginner glossary */}
      <div className="mt-4 border-t border-[#F0EFEA] pt-3">
        <button
          type="button"
          aria-expanded={showGlossary}
          onClick={() => setShowGlossary((v) => !v)}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-600 hover:text-zinc-900"
        >
          <span>
            Beginner terms explained ({plainLanguage.glossary.length})
          </span>
          {showGlossary ? (
            <ChevronUp className="h-3.5 w-3.5" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5" />
          )}
        </button>

        {showGlossary && (
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {plainLanguage.glossary.map((entry, idx) => {
              const term = entry.term ?? entry.title ?? `Term ${idx + 1}`;
              const def =
                entry.definition ?? entry.meaning ?? entry.explanation ?? "";
              return (
                <div
                  key={term}
                  className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3"
                >
                  <div className="text-xs font-semibold text-zinc-900">{term}</div>
                  <p className="mt-1 text-xs leading-relaxed text-zinc-600">{def}</p>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
};
