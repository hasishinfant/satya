# Accessibility

Satya is for first-time investors in India, so "accessible" means more than screen-reader support. It also means plain language, Hindi, and never making a number depend on colour or a chart alone. The target is **WCAG 2.1 AA**.

## How it is checked

- **Automated, in CI:** a Playwright test loads a finished analysis and runs **axe-core** with the WCAG 2.0/2.1 A and AA rules. Any serious or critical issue fails the build (`frontend/e2e/app.spec.js`). That includes colour contrast, names on every control, and the label-in-name rule for voice control users.
- **Browser tests:** the same Playwright suite drives the real app through search, the news feed, re-runs and the flow diagram using accessible roles and names (`getByRole`), so a control that loses its name breaks a test.

## What is in place

| Area | What the user gets | Where |
|---|---|---|
| **Language** | Every explanation in plain English and simple Hindi, switchable in place. The Hindi text has `lang="hi"`, so screen readers switch voice. | `panels.jsx` |
| **Read aloud** | One button reads the summary in `en-IN` or `hi-IN` using the browser's own speech. Nothing is sent to a server. | `panels.jsx` |
| **Plain words** | Each forecast is a sentence ("62% probability that RELIANCE beats the NIFTY 50 over the next 4 weeks"), and a jargon list explains the terms used. | `Verdict.jsx`, `agents.explain` |
| **Keyboard** | All controls are native buttons, links and inputs. Every node of the evidence-flow diagram is focusable (`role="button"`) and opens its evidence with Enter or Space. Drawers are modal: focus moves to their heading on open, Tab and Shift+Tab stay inside, Escape closes them, and focus returns to the button that opened them (covered by a browser test). A **Skip to results** link comes first. | `EvidenceFlow.jsx`, `ui.jsx`, `App.jsx` |
| **Visible focus** | A 2 px `:focus-visible` outline on everything. Flow nodes get their own dashed focus ring. | `styles.css` |
| **Screen readers** | The flow diagram also exists as a hidden table with a caption. Charts have `role="img"` and an `aria-label` with the actual numbers (calibration bins, returns, drawdown). The probability gauge is a `role="meter"` with its value. Progress and results are `aria-live` regions, errors are `role="alert"`, and the results area is `aria-busy` while loading. Icon-only parts are `aria-hidden`, and "opens in a new tab" is announced. | `EvidenceFlow.jsx`, `charts.jsx`, `ui.jsx`, `Progress.jsx` |
| **Not colour alone** | Every status has a word next to its colour (Accepted, Quarantined, Unverified, Hype), blocked nodes also carry a ✕ mark, and the metrics are a captioned table. | `EvidenceFlow.jsx`, `Verdict.jsx` |
| **Motion** | `prefers-reduced-motion` turns off every animation, including the particles in the flow diagram. | `styles.css` |
| **Small screens** | The two-panel layout stacks at 1100 px and again at 700 px, and the flow diagram scrolls sideways instead of shrinking text. | `styles.css` |
| **No emoji** | Icons are drawn SVG with text labels, so screen readers don't read out emoji names. Enforced by a unit test. | `noEmoji.test.js` |

## Known gaps

- Contrast is checked by axe against the rendered page. The translucent panels are not checked against every possible background behind them.
- Read-aloud depends on the browser having a Hindi voice installed. Without one, the browser falls back to its default voice.

Report an accessibility problem as a GitHub issue. These count as bugs.
