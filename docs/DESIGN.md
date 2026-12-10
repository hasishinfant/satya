# Satya design spec: "Warm glass" theme and the evidence-flow experience

This spec turns a 25-frame reference animation into a design for Satya. It covers the theme, the screen layout, the components, the motion, and how Satya's real data drives each part.

The 25 reference frames are combined into one numbered sheet at `docs/design/reference-frames.jpg`. It is kept locally and git-ignored, because the reference is someone else's work.

> **What we borrow and what we don't.** The reference is someone else's dashboard (a telecom tower power monitor). We borrow the **style**: warm frosted glass, a Sankey flow, light-pulse tracing and linked highlighting. We do **not** copy its brand, logo, avatars, wording or data. Everything below is Satya's own content.

---

## 1. What the reference does, frame by frame

| Frames | What happens | Why it works |
|---|---|---|
| **01 → 03** | **Entrance.** The camera pans from right to left over a blurred warm background. The right detail panel slides in first, then the big flow panel and the top bar settle into place. | The user sees the *detail* (the verdict) first, then the *reasons* (the flow) appear behind it. |
| **04 → 09** | **Settle.** A very slow zoom (about 1.00 → 1.05 over ~3 s). The headline number and its sparkline update in place. Nothing else moves. | A calm "breathing" state. The eye rests on one number. |
| **10 → 11** | **Trace starts at the outcome.** The selected outcome node ("Output Voltage Low", pink, dashed outline) lights up. A bright pulse leaves it. | The story starts from the impact: *this is what happened.* |
| **12 → 13** | **Pulse travels backwards** along the highlighted ribbons: outcome → specific causes → subcategories. The glow takes each node's severity colour (pink, then amber). | The user *watches* the cause chain instead of reading it. |
| **14 → 17** | **Pulse arrives at the root cause** ("Power Loss", green) and fades. The dashed "selected" outlines drop away. | The trace ends on the answer: *this is why.* |
| **18** | **The pointer appears** (a soft 3D cursor) at the top of the detail panel. | Hands control to the user. |
| **19 → 20** | **Linked highlight.** Hovering the "Power Loss" row in the detail table lights that row amber, and the **whole Sankey re-colours by severity**: every node and ribbon takes its colour. | One hover connects the table and the diagram. Two views, one story. |
| **21 → 24** | The pointer moves over the tabs, the bar chart and the line chart. The Sankey **stays coloured**, so the user explores with full context. | Exploration never loses the map. |
| **25** | The pointer leaves. A calm final state: coloured flow, steady panel. | The resting state *is* the summary. |

**The idea in one line:** *show the verdict, trace it back to its causes with light, then let the user explore with everything linked.* That is exactly Satya's job: a forecast, traced back to cited evidence, with rumours visibly stopped.

---

## 2. How Satya uses it, end to end

### 2.1 Screen map

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ ◉ Satya   [ Search NSE stock…      ⌘K ]  [● FEED 3 items] [● LAST RUN 2 min] [?] │  top bar (glass pills)
├──────────────────────────────────────────────────┬────────────────────────────┤
│ Evidence Flow                    ┌────────┐┌─────┐│ HDFC Bank      [HDFCBANK.NS]│
│ How each source reached the       │Evidence││Run  ││ ┌─────────────────────────┐ │
│ forecast                          │  24    ││ #2  ││ │⚡ Beats NIFTY (4 wk) ∿ 47%│ │  KPI card
│                                   └────────┘└─────┘│ └─────────────────────────┘ │
│  SOURCE      GATEKEEPER     DEBATE      IMPACT     │ ● Quarantined: F3 hidden …  │  alert strip
│  ▐Price ───▶ ▐Accepted ───▶ ▐Bull ───▶ ▐Raises    │ 3-month return  +6.0% ●Up   │
│  ▐Filings ─▶ ▐           ─▶ ▐Bear ───▶ ▐Lowers    │ Volatility      22%   ●Mid  │  metric table
│  ▐News ────▶ ▐Unverified ✕  ▐Skeptic ▶ ▐Neutral   │ Beta            1.1   ●Mid  │  (hover = linked
│  ▐Your feed▶ ▐Quarantined ✕                        │ Rate exposure   High  ●High │   highlight)
│                                                    │ [Forecast][Debate][Evidence]│  tabs
│  Status ▬ Accepted ▬ Unverified/Hype ▬ Blocked ▬ Info│ ┌ Forecast drivers (bars) ┐ │
│                                                    │ └ Price vs NIFTY (line)   ┘ │
├────────────────────────────────────────────────────┴────────────────────────────┤
│ ⚠ Educational research, not investment advice. No real trades.   [+ Add news]   │  footer bar
└───────────────────────────────────────────────────────────────────────────────┘
```

- **Left, big glass panel = the Evidence Flow** (this replaces "Tower Power Flow").
- **Right, dark panel = the Stock Verdict** (this replaces "Sector 1 Power Path").
- **The news feed / Quick tests** open from **+ Add news** as a glass drawer. The judges' "add an item and re-run" action stays one click away.
- The disclaimer stays visible on every screen (a handbook rule).
- No team avatars, model names or decorative status chips. You asked for no meta labels, and every chip must show something real.

### 2.2 The Evidence Flow (Sankey) maps to real data

Four columns, left to right, all built from the `/api/analyze` response:

| Column | Nodes | Built from |
|---|---|---|
| **Source** | Price data · Filings & results · News · Your feed | `evidence[].kind` / `origin` and `rejected[]` (`origin == "user"` → *Your feed*) |
| **Gatekeeper** | Accepted · Hype · Unverified · Quarantined · Coordinated | accepted = `evidence[]`; the rest = `rejected[].status` |
| **Debate** | Bull · Bear · Skeptic | `debate.{bull,bear,skeptic}.arguments[].evidence_id` |
| **Impact** | Raises forecast · Lowers forecast · Context only | `forecast.prior_components[].effect` (sign) plus the side that argued (bull = raises, bear = lowers) |

- **Ribbon width** = number of evidence items (or cited claims) flowing between two nodes.
- **Blocked items stop at the Gatekeeper column.** The ribbons for Unverified, Hype, Quarantined and Coordinated end in a red **✕** cap and never reach the debate. This is the manipulation defence (20% of the score), shown visually. A judge *sees* the fake fraud claim stop.
- Hovering a node shows a tooltip with the IDs and titles (`F2 · "Promoter arrested…" · UNVERIFIED: no tier-1 corroboration`). Clicking opens the existing evidence list scrolled to that item.

### 2.3 The end-to-end journey (each step mapped to reference frames)

| # | User does | Satya shows | Reference |
|---|---|---|---|
| 1 | Opens the app | Background fades in. The verdict panel slides in from the right (empty state: "Pick a stock"), then the flow panel with a faint skeleton of the four columns. | 01–03 |
| 2 | Picks or searches a stock, presses **Analyse** | The four columns fill **in pipeline order** while the request runs: Source (fetching) → Gatekeeper (screening) → Debate (agents arguing) → Impact. Each column gets a soft shimmer while it waits, and the step label reads *Researching… / Screening… / Debating… / Judging…*. | 04–09 (calm) |
| 3 | Result arrives | The KPI number **counts up once** from 50% to the forecast (e.g. 47%) over 600 ms. The sparkline draws in (one point per run). Ribbons grow in from left to right. | 04–09 |
| 4 | (automatic, once) | **Trace pulse.** It starts at the strongest Impact node, travels back through Debate and Gatekeeper, and lands on the source evidence that drove the forecast. Each node it passes shows its evidence ID chip (`E4`, `F1`). Total 1.6 s. | 10–17 |
| 5 | Hovers a row in the metric table (e.g. *Rate exposure*) | **Linked highlight.** That row glows amber. In the flow, the related ribbons (e.g. the F1 rate-hike path) go full colour and the rest dim to 25%. Moving off restores the coloured resting state. | 19–20 |
| 6 | Hovers a debate claim or a driver bar | Same linked highlight, from the other side: the claim's `evidence_id` path lights up in the flow. | 21–23 |
| 7 | **+ Add news** → a Quick test (rate hike, fake fraud, poisoned doc) → **Re-run** | The new item drops into the Source column as a new node with a "NEW" tag. On re-run, only the changed paths animate: the rate hike flows through to **Lowers forecast**; the fake fraud claim stops at **Unverified ✕**; the poisoned document stops at **Quarantined ✕** with a brief red flash. The KPI number animates old → new (49% → 47%) and the "What changed" card slides up. | 10–17 replayed for new items |
| 8 | Explores tabs: Forecast / Debate / Evidence / Portfolio | The flow stays coloured as the user's map (frames 21–24). | 21–25 |

---

## 3. Design tokens

Paste into `frontend/src/styles.css` `:root` (it replaces the current dark-navy tokens).

```css
:root {
  /* Backdrop: warm blurred gradient */
  --bg-1: #cdbda6;          /* sand */
  --bg-2: #9a948c;          /* warm grey */
  --bg-3: #7d8069;          /* olive haze, used only at the edges */

  /* Glass surfaces */
  --glass:        rgba(96, 84, 74, 0.62);   /* big flow panel (warm taupe glass) */
  --glass-strong: rgba(58, 56, 55, 0.88);   /* verdict panel (charcoal glass) */
  --inset:        rgba(36, 35, 34, 0.72);   /* cards inside a panel, chart wells */
  --pill:         rgba(120, 112, 104, 0.55);/* top-bar pills, chips */
  --edge:         rgba(255, 255, 255, 0.14);/* 1px rim light on every glass edge */
  --edge-soft:    rgba(255, 255, 255, 0.06);/* table separators, grid lines */
  --blur: 28px;

  /* Text */
  --text:   #f4efe9;
  --text-2: #d9d1c7;        /* labels */
  --muted:  #b5aca1;        /* captions: check 4.5:1 on its real background */

  /* Status (shared by flow, table, charts and legend) */
  --ok:      #4cc27a;  --ok-glow:   rgba(76, 194, 122, .55);   /* accepted / stable */
  --warn:    #f2c46b;  --warn-glow: rgba(242, 196, 107, .55);  /* hype / unverified / medium */
  --orange:  #f39a4a;                                           /* elevated */
  --bad:     #f06a82;  --bad-glow:  rgba(240, 106, 130, .55);  /* quarantined / critical / lowers */
  --info:    #8d8780;                                           /* neutral / context */

  /* Shape and shadow */
  --r-panel: 18px; --r-card: 12px; --r-pill: 10px;
  --shadow: 0 30px 60px -20px rgba(40, 30, 20, .45), inset 0 1px 0 var(--edge);

  /* Type */
  --font-ui:  "Manrope", system-ui, sans-serif;
  --font-num: "Barlow Condensed", "Manrope", sans-serif;   /* tall numerals: 47%, 24 */

  /* Motion */
  --ease-out: cubic-bezier(.22, 1, .36, 1);
  --ease-in-out: cubic-bezier(.65, 0, .35, 1);
}

body {
  background:
    radial-gradient(60% 80% at 85% 40%, var(--bg-3) 0%, transparent 60%),
    radial-gradient(70% 90% at 20% 10%, var(--bg-2) 0%, transparent 70%),
    linear-gradient(120deg, var(--bg-2), var(--bg-1) 55%, var(--bg-2));
  font-family: var(--font-ui);
  color: var(--text);
}
.glass {
  background: var(--glass);
  backdrop-filter: blur(var(--blur)) saturate(1.2);
  border: 1px solid var(--edge);
  border-radius: var(--r-panel);
  box-shadow: var(--shadow);
}
```

Fonts come from Google Fonts. The CSP already allows `fonts.googleapis.com` and `fonts.gstatic.com`.

### Type scale

| Use | Font | Size / weight | Example |
|---|---|---|---|
| Panel title | UI | 28px / 400, tracking −0.01em | *Evidence Flow* |
| Side panel title | UI | 19px / 500 | *HDFC Bank* |
| Column headers | UI | 10.5px / 500, UPPERCASE, tracking .08em, `--muted` | SOURCE · GATEKEEPER |
| Node label | UI | 12px / 600 | *Your feed* |
| Node count chip | UI | 11px / 700 + 10px / 400 muted | **3** (12%) |
| Big KPI | NUM | 40px / 400, tabular | 47% |
| Stat tile number | NUM | 34px / 400 | 24 |
| Table text | UI | 13px / 400; status 13px / 500 in status colour | Volatility · 22% · ● Mid |
| Pill label | UI | 9.5px / 700 UPPERCASE (coloured) over 11px / 400 | ● FEED / 3 items |

---

## 4. Components

1. **Top bar pills:** glass pills, 40px high, radius 10. Each status pill has two lines: a tiny coloured uppercase label with a dot (`● LAST RUN` in green, `● FEED` in amber when it holds unscreened items) and a plain value below. Icon buttons are 40×40 squares in the same glass.
2. **Stat tiles** (top right of the flow panel): an inset card with an icon square, a label and subtitle, and a big NUM number on the right. Satya shows: *Evidence · 24 items*, *Blocked · 2*, *Run · #2*.
3. **KPI card:** a 3px left accent bar in the direction colour (green = outperform, pink = underperform, amber = neutral). Bolt icon and label, then a glowing sparkline of the forecast across runs (stroke 2px plus a blur-filter copy at 40% for glow), then the big number. It keeps `role="meter"` and its aria values.
4. **Alert strip:** an inset dark pill with a red dot icon and one-line red text with an ellipsis. Clicking it scrolls to the rejected item. It shows the most serious rejection (`Quarantined: F3 contains hidden instructions`). It is hidden when nothing was rejected.
5. **Metric table:** rows 34px with 1px `--edge-soft` separators. Value right-aligned and tabular. Status is a dot plus a word, never colour alone. A hovered or linked row gets an amber 12% fill and a 1px amber rim (frame 19).
6. **Segmented tabs:** three or four equal segments. Active = brighter inset; others = `--pill`.
7. **Chart wells:** inset cards with dotted grid lines (`--edge-soft`, dash 2 3) and a small legend at the top right.
   - *Bars:* forecast drivers from `prior_components`. Positive = green gradient, negative = pink gradient, with the strongest bar's gradient fading to transparent at its base (as in the reference's L2 bar).
   - *Line:* the stock against NIFTY using `series`. Pink or green line with a soft glow and an area fill from 25% → 0%.
8. **Sankey nodes:** slim vertical bars (14px wide, radius 4) set on a gentle **arc**: each column is rotated ±6° at its ends to give the curved "lens" look. Ribbons are cubic Béziers at 35% opacity in the source node's colour, fading to the target's colour.
   - *Selected:* a 1.5px dashed white outline (dash 4 3).
   - *Pulse:* a `stroke-dasharray` highlight running along the path with a `feGaussianBlur` glow.
9. **Legend:** bottom left, bold "Status" label, then swatches: *Accepted · Unverified/Hype · Blocked · Info*.
10. **Cursor:** the reference's 3D cursor is a recording prop. **Do not ship a custom cursor.** Use the system pointer.

---

## 5. Motion spec

| Name | Trigger | Animation | Duration / easing |
|---|---|---|---|
| `enter-panels` | first load | verdict panel `translateX(40px)→0, opacity 0→1`, then flow panel and top bar with 120 ms stagger; background `scale(1.04)→1` | 700 ms, `--ease-out` |
| `fill-columns` | while analysing | column shimmer (gradient sweep), labels step through Researching → Screening → Debating → Judging | loops until response |
| `grow-ribbons` | result | ribbons `stroke-dashoffset` from full length → 0, column by column, left → right | 900 ms total, 120 ms column stagger |
| `count-up` | result / re-run | KPI number old → new with `requestAnimationFrame`, tabular digits | 600 ms, `--ease-out` |
| `trace-pulse` | once after result; again for each NEW feed item on re-run | outcome node glows (scale 1.0→1.06, glow 0→1), then a light segment travels each ribbon back to its source; each node flashes as it passes | 1600 ms total, `--ease-in-out` |
| `linked-highlight` | hover or focus on a row, claim or bar | related ribbons go to 100% opacity, others to 25%; matched table row gets the amber rim | 180 ms in, 240 ms out |
| `block-flash` | a blocked item appears | red ✕ cap pops (scale 0.6→1) and a short red glow | 300 ms |
| `what-changed` | re-run | change card slides up 12px and fades in | 400 ms |

**Rules:**

- **No fake live data.** The reference's health number moves on its own (69.0 ↔ 69.9%) because that tower data really streams. Satya's forecast must **never jitter**: a probability that moves without new evidence would undercut the "calibrated and trustworthy" score. Numbers change only when a run finishes, and they animate once.
- **The slow zoom (frames 04–09)** is for the demo video only. Do not zoom the real UI.
- `prefers-reduced-motion: reduce` turns every animation into an instant state change. The trace becomes a static highlight that stays for 2 s.

---

## 6. Accessibility in the new theme

- **Contrast on glass:** translucent panels change with the background. Test `--muted` and the status colours against the darkest and lightest point behind each panel; aim for 4.5:1 for text and 3:1 for chart marks. If a pair fails, raise the panel opacity, not the text size.
- **Never colour alone:** every status keeps its word or icon (✕ for blocked, ● plus the word in tables).
- **Keyboard:** every Sankey node and ribbon group is focusable (`tabindex=0`, `role="button"`, `aria-label="F2 fake fraud claim, Unverified, blocked before the debate"`). Focus triggers the same linked highlight as hover.
- **Screen readers:** the flow gets a visually hidden table version (Source → Status → Agent → Impact) so the diagram isn't the only way to get the information.
- Keep everything already in place: skip link, live region for results, `lang="hi"` on the Hindi text, table captions.

---

## 7. Build plan (in this repo)

**Status:** steps 1–3 are built (warm-glass theme, two-panel layout with drawers, `frontend/src/EvidenceFlow.jsx`). Steps 4–7 are still to do.

1. **Tokens and surfaces:** replace `:root` in `frontend/src/styles.css`, add `.glass`, restyle `.card`, buttons, inputs, chips and tabs. *(about 1 hour)*
2. **Layout:** a two-panel grid (`minmax(0,1fr) 420px`); the feed moves to a drawer opened from **+ Add news**; the "How Satya works" text moves under a `?` button. *(about 1 hour)*
3. **`EvidenceFlow.jsx`:** build nodes and links from the response (section 2.2). Lay out with `d3-sankey` (one small dependency) or by hand (4 fixed columns: sort, stack, Bézier). Render as SVG with a `<filter id="glow">`. *(about 3 hours)*
4. **Linked highlight:** one `highlight` state in `App` (a set of evidence IDs). The table, claims, bars and flow all read and write it. *(about 1 hour)*
5. **Motion:** CSS transitions plus a small `useCountUp` hook; trace pulse with `stroke-dashoffset` keyframes; a reduced-motion guard. *(about 1.5 hours)*
6. **Verdict panel:** KPI card, alert strip, metric table, tabs, two chart wells. *(about 1.5 hours)*
7. **Check:** run the three Market Shocks and confirm the flow shows the rate hike reaching *Lowers forecast* and the two fakes stopping at ✕. Then contrast-check, keyboard-only run-through, and mobile (the panels stack, the flow scrolls sideways). *(about 1 hour)*

**Done when:** a judge can open the app, analyse a stock, and *see* in one picture which evidence pushed the forecast and which rumours were stopped, then add news, re-run and watch only the changed paths light up.
