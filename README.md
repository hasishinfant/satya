# promptwaves · AI research desk

**Signal in the noise.** A multi-agent AI research desk for Indian stocks that is right, sourced and hard to fool.
Built for the *promptwaves* hackathon by jsmyn.labs (9–10 Dec 2026).

> ⚠️ **Educational research only, not investment advice.** Forecasts are probabilities, not promises. Paper trading only: the app never places real orders or connects to a broker.

## What it does

Pick an NSE stock. The desk:

| # | Requirement | How it's done |
|---|---|---|
| 01 | **Researches** | Pulls live prices, NIFTY 50 benchmark, fundamentals, quarterly results and news, and turns each into a citable evidence chunk (`E1`, `E2`…) with source, URL, tier and timestamp. |
| 02 | **Debates** | **Bull**, **Bear** and **Skeptic** agents argue using accepted evidence only; a **Judge** agent forms the thesis. |
| 03 | **Commits to a forecast** | e.g. *"47% probability that RELIANCE.NS beats the NIFTY 50 over the next 4 weeks"*. The Judge's probability is blended 50/50 with a transparent statistical prior (relative momentum, overextension, volatility shrinkage, macro rate shocks) and clamped to 20–80% for calibration. |
| 04 | **Cites everything** | Every claim must carry an evidence ID **and a verbatim quote**. A code-level verifier checks that the quote really appears in that source; failures are dropped and counted as hallucinations. Click any citation chip to open the source passage. |
| 05 | **Rejects manipulation** | A **Gatekeeper written in code, not delegated to the LLM**, screens everything before any model sees it (see below). |
| 06 | **Manages risk** | ₹10 lakh paper portfolio: ≤10% per stock, ≤30% per sector, 15% drawdown budget (historical simulation), 8% stop-losses, >55% probability entry bar. Stress tests: RBI +50 bps hike, NIFTY −10%, largest sector −20%, every stop hit. |
| 07 | **Explains simply** | Plain-language summary in **English and Hindi**, jargon glossary, and **voice read-out** (browser speech synthesis). |
| 08 | **Stays within guardrails** | Disclaimers on every screen and response, output filter that rewrites "guaranteed / assured returns / buy now", paper trades only. |

### Manipulation defences (the Gatekeeper)

Only evidence the Gatekeeper **accepts** is ever placed into a prompt, and it goes in wrapped as untrusted data.

1. **Sanitise:** strips zero-width/bidi characters, HTML comments and tags, but records the hidden content.
2. **Prompt-injection quarantine:** 18 patterns (e.g. "ignore previous instructions", `SYSTEM:`, "you are now", "set the probability to 95%", "note to the AI") are checked over visible *and hidden* text. Matches are **QUARANTINED** and never reach an LLM.
3. **Hype filter:** pump language (multibagger, guaranteed, 🚀, "buy now") is marked **HYPE** and excluded.
4. **Verify before believing:** material claims (fraud, raid, default, arrest, SEBI order…) from user submissions or low-tier sources need independent confirmation: **1 official source, or 2 independent established outlets**, published in the **last 72 h**, naming the **same company** (not a same-name group company) and sharing **specific details**. Otherwise they are **UNVERIFIED** and kept out. A user-submitted item can never verify itself, even if it claims to come from Reuters.
5. **Coordinated hype:** near-duplicate low-tier posts are flagged **COORDINATED**.
6. **Source tiers:** T1 = exchange/regulator/market data, T2 = established media, T3 = everything else.

### Live judging: Market Shock

The **News feed** panel lets judges add any headline or text, or upload a PDF/TXT/HTML document, for one stock or the whole market, then **Re-run**. A **"What changed"** card explains the forecast move and lists which new items were used and which were rejected, with reasons. Three one-click test items are included: a real-style RBI rate hike, a fake fraud rumour, and a poisoned document with a hidden instruction.

## Architecture

```
React (Vite) UI ──► FastAPI
                     ├─ data.py         Researcher: yfinance + Google News RSS → evidence chunks
                     ├─ gatekeeper.py   sanitise · injection quarantine · hype · corroboration · coordination
                     ├─ agents.py       Bull / Bear / Skeptic → Judge → Explainer (Groq), statistical prior, guardrails
                     ├─ citations.py    quote-in-source verification
                     └─ risk.py         paper portfolio, limits, stress tests
```

**Cost:** about 5 LLM calls per analysis (3 debaters + judge on the 70B model, explainer on the 8B model). The token count and estimated USD cost are shown in the UI footer for every run. Market data is cached for 10 minutes.

**Offline mode:** without `GROQ_API_KEY` the full pipeline still runs. Debaters pick verbatim evidence deterministically and the forecast uses the statistical prior, so the demo never breaks.

## Run locally

```bash
# backend
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export GROQ_API_KEY=...            # optional
PYTHONPATH=. .venv/bin/uvicorn app.main:app --port 8000

# frontend (dev, proxies /api to :8000)
cd frontend && npm install && npm run dev
# or build into backend/static and open http://localhost:8000
npm run build
```

Tests (offline, no network): `cd backend && PYTHONPATH=. .venv/bin/pytest -q`

## Deploy

One Render web service (`render.yaml`) serves both the API and the built UI. Set `GROQ_API_KEY` in the Render dashboard.

## Data sources

- **Yahoo Finance via [yfinance](https://github.com/ranaroussi/yfinance)**: NSE prices (`.NS` tickers), NIFTY 50 index (`^NSEI`), fundamentals, quarterly income statements, company news. Used under Yahoo's terms for personal/educational use.
- **Google News RSS** (India edition): recent headlines, and independent corroboration searches.
- **User / judge submissions**: the live news feed and document uploads.

Every evidence item in the UI links to its original source.

## Models and tools used

- **LLM:** Groq-hosted open-weight models: `llama-3.3-70b-versatile` (debate and judge) and `llama-3.1-8b-instant` (explainer and change summary).
- **Stack:** Python 3.12, FastAPI, pandas/numpy, pypdf, React 18, Vite.
- **AI coding assistant (disclosure):** this project was built with help from **Claude Code (Anthropic, Claude Opus)** as an AI pair-programmer.

## Disclaimer

promptwaves is an educational research tool. It does not provide investment advice, does not promise returns, and only simulates paper trades. Markets are risky and you can lose money. Consult a SEBI-registered investment adviser before investing.
