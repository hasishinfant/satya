# Satya

**An AI research desk for Indian stocks that cites every claim, says how sure it really is, and cannot be talked into a fake story.**

[![CI](https://github.com/hasishinfant/satya/actions/workflows/ci.yml/badge.svg)](https://github.com/hasishinfant/satya/actions/workflows/ci.yml) · **[Live app: satya-sage.vercel.app](https://satya-sage.vercel.app)** · Built for *promptwaves* by jsmyn.labs

> Educational research only, not investment advice. Paper trading only.

![Satya: live analysis, the Gatekeeper blocking a poisoned PDF, the cited debate, and the phone view](docs/screenshots/satya.jpg)

## Chosen vertical

**Finance: a stock research assistant for Indian retail investors.** The persona is a first-time investor who gets tips on Telegram and WhatsApp and cannot tell a real story from a pump. Satya adapts to that user's context: the stock they pick, the news they add to the feed, the documents they upload, and the positions already in their paper portfolio.

## Approach and logic

Indian retail investors get stock tips from Telegram channels and forwarded "analyst notes": hype, often coordinated, rarely sourced. Plain AI tools make it worse. They repeat rumours, invent numbers, obey instructions hidden in PDFs, and claim conviction no data supports.

Satya works the other way round:

| Rule | In the app |
|---|---|
| **No source, no claim** | Every argument cites an evidence ID and a verbatim quote. Code checks that the quote and every number are really in the source. |
| **Nothing unverified gets in** | Fraud rumours and fake rate cuts are held back until an official source or two established outlets confirm them. |
| **Instructions in data are attacks** | Hidden text, look-alike letters, base64, Hindi or Tamil instructions are quarantined before any model reads them. |
| **Say how sure you really are** | Each forecast shows its held-out track record, and says so plainly when that record is a coin flip. |
| **Bet only with a tested edge** | The paper portfolio holds cash unless the backtest shows an edge, and explains why. |

## How the solution works

```mermaid
flowchart LR
    U["Browser<br/>feed, uploads"] --> R["Researcher<br/>Yahoo Finance, Google News"]
    R --> G{"Gatekeeper<br/>code + Prompt Guard 2"}
    G -->|"quarantined, unverified,<br/>hype, coordinated"| X["Rejected panel"]
    G -->|accepted| D["Bull, Bear, Skeptic<br/>3 model families"]
    D --> C["Citation checker"]
    C -->|dropped| H["Hallucinations caught"]
    C --> J["Judge + statistical prior"]
    J --> K["Risk manager<br/>sizing, VaR, stress tests"]
    J --> E["Explainer<br/>English, Hindi"]
    K --> O["Streamed verdict"]
    E --> O
```

Each step streams to the browser as it finishes. Only accepted evidence ever enters a prompt.

**Try it:** open [RELIANCE](https://satya-sage.vercel.app/?t=RELIANCE). In the **News feed**, add *Poisoned document* and *Fake shock: fraud rumour*, then **Re-run**: both stop at the Gatekeeper with reasons. Add *Real shock: RBI rate hike* and the forecast moves, with **What changed** explaining why.

## Decisions it makes from context

- **New evidence:** a real RBI hike moves rate-sensitive sectors; a rumour without confirmation changes nothing, and the app says why.
- **Its own track record:** a forecast in a band with no tested edge is labelled a coin flip, and the portfolio does not bet on it.
- **The user's portfolio:** sizing shrinks for stocks that move with existing holdings, and sector and volatility limits block over-concentration.
- **Available budget:** if the free-tier models are busy, agents switch to rule-based picks from the same cited evidence instead of failing.

## Proof

| Claim | Evidence |
|---|---|
| Honest forecast | Held-out backtest, 4,200 forecasts: Brier **0.2497** vs 0.2500 for a coin flip. Only the 54%+ band has a real record (**64%** hit rate, 95% interval 51–75%), and only that band is traded. |
| Tested, not tuned | A pre-registered search over 189 factor models found nothing better on unseen dates. We kept the simple prior and published the negative result (`factor_search.json`). |
| Hard to fool | 23 red-team attacks (leetspeak, Cyrillic, base64, Tamil, hidden PDF text, fake JSON output), all caught. Zero false alarms on 877 real news items. |
| Catches hallucinations | On a live run the Bull claimed "coal-to-gas projects"; the source said biogas. The claim was dropped. |
| Holds up under judging | Shared first look is CDN-cached (0.4 s on a hit). Every run finishes within 60 s on Groq's free tier, falling back to rule-based picks if the models are busy. |
| Tested code | 112 pytest, 81 Vitest and 10 Playwright tests, plus ruff, pyright and ESLint in CI on every push. axe-core: no serious issues. |

**Risk:** ≤10% per stock, ≤30% per sector, ≤15% volatility, 8% stops, VaR / ES in ₹, and stress tests for an RBI hike, NIFTY −10% and a sector crash.

## Stack

**Frontend:** React 18, Vite, hand-built SVG · **Backend:** Python 3.12, FastAPI, pandas, pypdf · **Hosting:** Vercel (static UI plus one Python function)

| Agent | Model (Groq, free tier) |
|---|---|
| Bull · Bear · Skeptic | `qwen/qwen3.8-27b` · `openai/gpt-oss-20b` · `openai/gpt-oss-120b` |
| Judge | `openai/gpt-oss-120b` |
| Explainer, claim check | `openai/gpt-oss-20b` |
| Injection classifier | `meta-llama/llama-prompt-guard-2-86m` |

**Data:** Yahoo Finance via [yfinance](https://github.com/ranaroussi/yfinance) (NSE prices, NIFTY 50, fundamentals, results, news), Google News RSS (headlines and verification searches), and user submissions. Every evidence item links to its source.

## Assumptions

- Covers the 50 NIFTY 50 stocks; the question is always "will it beat the NIFTY 50 over the next 4 weeks?"
- Yahoo Finance and Google News are free and can be delayed or incomplete; every item shows its source and time.
- An official source (exchange, regulator, company) or two established outlets are enough to confirm a material claim.
- Runs on Groq's free tier: about 200k tokens a day per model, so shared results are cached for 15 minutes.
- Paper trading only, with a notional ₹10 lakh. No broker, no real orders.
- No accounts: each browser keeps its own feed and portfolio, so users never see each other's data.

## Run locally

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo "GROQ_API_KEY=..." > .env   # optional; without it the app runs offline
PYTHONPATH=. .venv/bin/uvicorn app.main:app --port 8000

cd frontend && npm install && npm run dev
```

Tests need no key: `pytest -q` from the repo root, plus `npm test` and `npm run e2e` in `frontend/`. To deploy, run `vercel --prod` with `GROQ_API_KEY`, `MEMO_SECRET` and `TRUST_PROXY=1` set.

---

*Satya is an educational tool. It gives no investment advice, promises no returns, and only simulates trades. Consult a SEBI-registered adviser before investing.*
