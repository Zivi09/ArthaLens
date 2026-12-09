# SignalDesk AI — Verification & Test Report

All checks below were executed directly against the current repository state.

| Verification Suite | Command | Result | Details |
|---|---|---|---|
| **Backend Unit, Shock & Security Tests** | `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` | **Passed (`23 / 23` in `52.41s`)** | Covers research ingestion & NSE search (`4`), multi-agent debate & forecast (`2`), verbatim, numeric & SHA-256 citation verification (`3`), manipulation, all 3 Market Shocks & verified non-rate-hike shock + deterministic no-Gemini mode (`5`), paper portfolio, 3 investor profiles & 5 stress tests (`3`), guardrails & explainability E2E (`2`), walk-forward Brier calibration, Unicode NFKC/HTML-entity defense & HTTP hardening (`4`) |
| **Frontend TypeScript & Vite Bundle** | `npm --prefix frontend run build` (`tsc && vite build`) | **Passed (exit code `0` in `33.30s`)** | `1588 modules transformed`; emitted `dist/index.html`, `dist/assets/index-CjoedI1h.css`, `dist/assets/index-CuxTnrq6.js` |

## Coverage Summary
- **Citation Grounding**: `100%` of debate and forecast claims verified programmatically against `trusted_documents` passages with exact quote matching, numeric token faithfulness, and SHA-256 digests; fabricated numbers, missing quotes, or quarantined claims are rejected.
- **Zero-Hallucination Optional LLM**: Works 100% deterministically without Gemini (`DESK_USE_LLM=0` or on timeout/`503`/missing key), and discards any Gemini reply that invents ungrounded numbers or promised-return phrasing.
- **Market Shock Resilience**: Verified RBI `+50 bps` rate hike and clean Tier-1 custom news updates forecast & portfolio accurately; fake fraud rumours and hidden/Unicode-obfuscated prompt injections are quarantined with zero forecast drift.
- **Risk Constraints**: Paper portfolio (`₹10,00,000` virtual capital) adapts across `Cautious`, `Balanced`, and `Adventurous` profiles and evaluates 5 macro stress-test scenarios.
- **Compliance & Hardening**: Prohibited return promises stripped; SEBI & educational disclosures active; HTTP `POST` JSON content-type (`415`), `128 KB` body limit (`413`), and security response headers enforced.
