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
| Reasoning you can audit | The judge must justify every point it moves the forecast with a cited step (*"E7 results beat: +3 pts"*). Code checks each quote, caps each step at 8 points, sets aside steps that re-use data the statistical model already counts, and computes the judge's number as prior + verified steps. The verdict shows the whole ladder from 50% to the final number. |
| Catches hallucinations | On a live run the Bull claimed "coal-to-gas projects"; the source said biogas. The claim was dropped. |
| Holds up under judging | Shared first look is CDN-cached (0.4 s on a hit). Every run finishes within 60 s on Groq's free tier, falling back to rule-based picks if the models are busy. |
| Tested code | 185 pytest (90%+ coverage, enforced), 110 Vitest (95%+ coverage, enforced) and 15 Playwright tests (one runs axe-core for WCAG 2.1 AA), plus ruff, pyright, ESLint, `pip-audit` and `npm audit` in CI on every push. |

**Risk:** ≤10% per stock, ≤30% per sector, ≤15% volatility, 8% stops, VaR / ES in ₹, and stress tests for an RBI hike, NIFTY −10% and a sector crash. A paper-trade ledger turns each rebalance into recorded trades (stop-loss exits first, then sells, then buys within the cash), charges 0.1% per trade, skips changes under ₹5,000 and tracks realised and unrealised P&L.

## Problem statement, requirement by requirement

| # | Requirement | How Satya meets it | Code |
|---|---|---|---|
| 1 | **Researches** | Live NSE prices, NIFTY 50, fundamentals, quarterly results, Yahoo and Google News headlines, plus the user's own news and PDFs. Each item becomes a citable evidence chunk with source, link, tier and time. | `backend/app/data.py` |
| 2 | **Debates** | Bull, Bear and Skeptic argue in parallel on three different model families, using accepted evidence only. A Judge weighs the arguments that survived citation checks. | `agents.debate`, `agents.judge` |
| 3 | **Commits to a forecast** | "62% probability that RELIANCE beats the NIFTY 50 over the next 4 weeks": half judge, half a statistical prior, with a likely range, three scenarios and the prior's held-out track record. | `agents.finalize_probability`, `scenarios.py`, `backtest.py` |
| 4 | **Cites everything** | Every claim carries an evidence ID and a verbatim quote. Code checks the quote and every number, and a second model checks that the source supports the claim. The thesis and explanations lose any sentence with a figure the evidence does not contain. Failures are dropped and shown. | `citations.py`, `agents.support_check` |
| 5 | **Rejects manipulation** | Prompt injection (regex in 3 languages plus Prompt Guard 2), hidden PDF/HTML text, unconfirmed rumours, links that do not say what the item claims, pump language and coordinated posts are blocked before any model sees them. | `gatekeeper.py`, `pdftext.py` |
| 6 | **Manages risk** | Position sizing with per-stock, sector and volatility caps, correlation-aware sizing, stops, VaR / ES and stress tests. Cash is held unless the backtest shows an edge. | `risk.py` |
| 7 | **Explains simply** | An 80–130 word summary in English and Hindi with read-aloud, a jargon list, and "what changed" after every re-run. | `agents.explain`, `agents.change_explanation`, `panels.jsx` |
| 8 | **Stays within guardrails** | Promised-return and buy/sell language is rewritten, a disclaimer is attached to every result, and trades are paper only. | `agents.guard`, `agents.DISCLAIMER` |

## Evaluation criteria, with evidence

| Criterion | Evidence in this repository |
|---|---|
| **Code quality** | Type hints on every function and a McCabe complexity limit of 10, enforced by ruff (`ANN`, `C90`), with bugbear, bandit, pyupgrade and import order. Blind `except Exception` is banned unless it re-raises or logs the traceback (`BLE`), and model-call failures are caught as one named tuple (`llm.CALL_ERRORS`). No function takes more than 6 arguments (`PLR0913`): the steps share a `Run` and a `Case` (`session.py`). No function is longer than 60 lines, in Python (checked by a test) or JavaScript (ESLint), and the frontend has the same complexity limit of 10. Python is formatted by `ruff format`. `pyright` in standard mode runs too, all in CI. One module per pipeline step; tunable numbers are named constants. |
| **Security** | Threat model in [`SECURITY.md`](SECURITY.md): two-layer injection screening, hidden-text extraction, corroboration rules, domain-only trust for user links, HMAC-signed run memos, `defusedxml`, streamed upload caps, a strict CSP with no `unsafe-inline` (a browser test checks nothing is blocked) and matching headers, rate limits, and no secrets in the browser. Every dependency is pinned, and CI fails on any known vulnerability (`pip-audit`, `npm audit`). |
| **Efficiency** | Measured below. One pooled HTTP client for every call. Market data (5 sources) and the three debaters run in parallel, and so do the plain-words explanation and the "what changed" note. Results are cached: research for 10 min; the debate is reused when the evidence fingerprint is unchanged; prompt-guard and citation-support verdicts too. The shared first look is CDN-cached for 15 min. Hashed assets are `immutable`, panels are code-split, and yfinance is imported lazily. Output tokens are capped, and models whose quota is spent are skipped instead of retried. |
| **Testing** | 185 pytest (API, defences, scenarios, reasoning steps, model failover, data parsing) with 90%+ line coverage and an 85% minimum in CI. 110 Vitest, including component tests that drive the whole app in jsdom against real API responses (`make_ui_fixture.py`), with 95%+ statement coverage and a 90% minimum in CI. 15 Playwright tests drive the real app in Chromium, including an axe-core accessibility check and a CSP check. All run offline with fake market data and no API key. |
| **Accessibility** | See [`ACCESSIBILITY.md`](ACCESSIBILITY.md): axe-core WCAG 2.1 AA check in CI, English and Hindi with read-aloud, keyboard-operable flow diagram, screen-reader table for the diagram, live regions, reduced motion, never colour alone. |
| **Problem statement alignment** | All eight requirements above, plus the live Market Shock test: a real RBI hike reprices rate-sensitive sectors, while fake shocks and poisoned documents move nothing. |

### Measured performance

Time spent in Satya's own code, offline, on an Apple-silicon laptop. Reproduce with `python backend/tests/bench.py`. Model calls and the market download are excluded, because they depend on Groq and Yahoo rather than on this code.

| Step | Time |
|---|---|
| Full pipeline, no user news | 1.9 ms |
| Full pipeline, 50 user news items (the maximum) | 8.1 ms |
| Gatekeeper screen, 50 items | 4.3 ms |
| Citation check, 50 claims | 1.0 ms |
| Portfolio, VaR and five stress tests, 10 positions | 4.2 ms |
| API cold start (import) | 0.7 s |
| JavaScript bundle (gzip) | 62 kB first load; result panels load on demand (1–1.5 kB each) |

End to end on the live site, a cached first look returns in 0.4 s, and an uncached run finishes within the 60 s budget. Most of that time is waiting on the models.

## Stack

**Frontend:** React 18, Vite, hand-built SVG · **Backend:** Python 3.12, FastAPI, pandas, pypdf · **Hosting:** Vercel (static UI plus one Python function)

| Agent | Model (Groq, free tier) |
|---|---|
| Bull · Bear · Skeptic | `qwen/qwen3.8-27b` · `openai/gpt-oss-20b` · `openai/gpt-oss-120b` |
| Judge | `openai/gpt-oss-120b`, medium reasoning (low when the run is rate limited) |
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
