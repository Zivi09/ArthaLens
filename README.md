# ArthaLens — Clear, Verifiable Multi-Agent Equity Research for India

> Built for **PromptWaves** (jsmyn.labs) — *"Clear, cited NSE research in English & हिन्दी."*
> **Educational Research Prototype Only** • **Simulated Paper Trading (₹10,00,000)** • **Not SEBI-Registered Investment Advice**

---

## System Architecture

```
                         ┌─────────────────────────────────────────┐
                         │   Live Judge Feed / Market Shock Panel  │
                         │  (Rate Hike | Fake Fraud | Poisoned Doc)│
                         └────────────────────┬────────────────────┘
                                              │
┌────────────────────────┐                    ▼                    ┌───────────────────────────┐
│ Live Indian Market Data│      ┌──────────────────────────┐       │    Manipulation Shield    │
│ • yfinance (.NS, ^NSEI)├─────►│  Document & Passage      ├──────►│ • Zero-width / HTML strip │
│ • NSE/BSE Filings      │      │  Ingestion & Indexer     │       │ • Prompt-injection regex  │
│ • Tier-1 RSS / News    │      └─────────────┬────────────┘       │ • Hype / Return-bait guard│
└────────────────────────┘                    │                    │ • Tier-1 corroboration    │
                                   Trusted    │   Quarantined      └─────────────┬─────────────┘
                                   Corpus     │   Signals                        │
                                              ▼                                  ▼
                         ┌─────────────────────────────────┐       ┌───────────────────────────┐
                         │   5-Agent Research Debate Desk  │       │ Quarantined Signals Panel │
                         │ 1. Bull Growth Analyst          │       │ (Excluded from Thesis)    │
                         │ 2. Bear Risk Skeptic            │       └───────────────────────────┘
                         │ 3. Macro & Valuation Analyst    │
                         │ 4. Forensic Manipulation Auditor│
                         │ 5. Chief Investment Judge       │
                         └────────────────┬────────────────┘
                                          │
          ┌───────────────────────────────┼───────────────────────────────┐
          ▼                               ▼                               ▼
┌───────────────────┐          ┌─────────────────────┐         ┌──────────────────────┐
│ Citation Verifier │          │ Committed Forecast  │         │ Paper Portfolio Risk │
│ • Verbatim quote  │          │ • Direction vs NIFTY│         │ • <=20% per stock    │
│ • Doc+passage span│          │ • Probability (%)   │         │ • <=35% per sector   │
│ • 0-hallucination │          │ • 4W–26W timeframe  │         │ • >=10% cash buffer  │
└───────────────────┘          └─────────────────────┘         │ • <=10% max drawdown │
                                          │                    │ • 5 Stress Tests     │
                                          ▼                    └──────────────────────┘
                         ┌─────────────────────────────────┐
                         │ Plain-Language & Guardrails UX  │
                         │ • English + हिन्दी (Hindi)      │
                         │ • Web Speech API Voice Readout  │
                         │ • SEBI & Risk Disclosures       │
                         └─────────────────────────────────┘
```

---

## Tech Stack

- **Backend**: Python 3.12, FastAPI, Uvicorn, Pydantic v2, `yfinance`, `numpy`, `pandas`, `httpx`, `feedparser`, `google-genai` (`gemini-2.5-flash` with deterministic grounded fallback), `pytest`.
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, `lucide-react`, Web Speech API (`window.speechSynthesis`) for English & Hindi audio summaries.
- **Verification**: 25 automated `pytest` checks covering all 8 mandatory requirements and all 3 Market Shock tests (`Rate Hike`, `Fake Fraud Allegation`, `Poisoned Document`).

---

## Chosen Vertical, Approach & Assumptions

- **Chosen Vertical**: **Indian Retail Equity Research & Risk Education (NSE)** — built for first-time Indian investors who need plain-language, fact-checked research instead of unverified tips or hype.
- **Approach & Logic**:
  1. **Pre-Agent Manipulation Shield**: Screens all filings, news, social posts, and injected feeds using Unicode NFKC normalization, HTML comment/entity stripping, and corroboration checks before any analyst sees them.
  2. **5-Agent Adversarial Debate**: Bull, Bear, Macro, and Fact-Check analysts argue strictly from verified passages, and a Judge commits to a calibrated 4–12 week probability vs. **NIFTY 50 (`^NSEI`)** using walk-forward validation with a 20-session embargo (reporting Holdout Brier & Directional Hit Rate).
  3. **Verbatim + SHA-256 Citation Audit**: Every factual claim must cite an existing passage containing every number in the claim.
  4. **Risk-Managed Paper Portfolio**: Sizes a ₹10,00,000 paper portfolio (Cautious / Balanced / Adventurous) within single-stock, sector, cash-cushion, and stop-loss limits, then runs **5 stress tests** (including Historical Worst 20-Day NIFTY Crash Replay and Empirical 95% Historical VaR).
- **Assumptions Made**:
  - Strictly **educational paper trading** (`₹10,00,000` virtual capital); no live brokerage execution or SEBI investment advice.
  - Material allegations (fraud, raids, defaults) are held out of analysis unless corroborated by an official filing or Tier-1 source.
  - When live `yfinance` / RSS endpoints time out or run offline, the desk transparently falls back to calibrated NSE baseline series and labels the data origin in the UI.

---

## Data Sources & APIs Used (Handbook Section 2.4 & Rule 4.1 Disclosure)

1. **`yfinance` (Yahoo Finance NSE Data)**: Live/delayed NSE equity quotes (`.NS` suffix such as `RELIANCE.NS`, `TCS.NS`, `HDFCBANK.NS`, `INFY.NS`, `ICICIBANK.NS`, `ITC.NS`, `SUNPHARMA.NS`, `TATAMOTORS.NS`) and NIFTY 50 benchmark (`^NSEI`), with 300-second TTL caching and calibrated offline fallback.
2. **Tier-1 Financial News RSS**: Economic Times / Google News India business RSS feeds (read-only, cited per article URL & timestamp).
3. **NSE/BSE Corporate Disclosures & RBI MPC Policy Bulletins**: Structured quarterly financial disclosures and macro policy announcements indexed into character-offset passages.
4. **Google Gemini API (`google-genai`, `gemini-2.5-flash`)**: Optional LLM synthesis for multi-agent debate narrative and beginner-friendly English/Hindi summaries (system automatically falls back to deterministic, corpus-grounded synthesis when `GEMINI_API_KEY` is unset).
5. **Optional Upstox Developer API**: Documented in `.env.example` for personal-use live quotes if desired.

> **AI Coding Assistant Disclosure (Rule 4.1)**: Built with assistance from Antigravity (Google Deepmind AI coding assistant) for architecture, code generation, and automated verification testing.

---

## Quick Start (Local Development)

### 1. Environment Setup
```powershell
copy .env.example .env
# Optionally add your GEMINI_API_KEY in .env (works out of the box even without one)
```

### 2. Run Backend (`http://127.0.0.1:8000`)
```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

### 3. Run Frontend (`http://localhost:5173`)
```powershell
cd frontend
npm install
npm run dev
```

### 4. Run Automated Tests & Market Shock Verification
```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

---

## Regulatory & Educational Disclaimer

ArthaLens is an **educational multi-agent AI research prototype** created for the PromptWaves hackathon. It is **not** a SEBI-registered investment adviser or research analyst. All forecasts are probabilistic estimates, not promises or guarantees. All portfolio allocations and stress tests operate strictly on **virtual paper capital (₹10,00,000)** with zero real money or live brokerage execution.
