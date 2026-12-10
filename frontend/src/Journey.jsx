import { Icon } from './icons'

// The user journey shown under "How it works": what you do, where on screen, and what Satya does for you.
const STEPS = [
  { key: 'pick', icon: 'target', title: 'Pick a stock', where: 'Top bar',
    text: 'Type a NIFTY 50 name, or tap a suggestion. The first look is ready in a few seconds.' },
  { key: 'flow', icon: 'flow', title: 'Watch the evidence flow', where: 'Evidence Flow',
    text: 'Every source travels through the Gatekeeper to the Bull or the Bear and on into the forecast. Blocked items stop at the Gatekeeper. Tap any box to see the item behind it.' },
  { key: 'verdict', icon: 'activity', title: 'Read the verdict', where: 'Verdict panel',
    text: 'The chance this stock beats the NIFTY 50 over the next 4 weeks, a likely range, and bear, base and bull cases in rupees.' },
  { key: 'cite', icon: 'file', title: 'Check every reason', where: 'Citation chips, like E2',
    text: 'Tap a chip to open the exact source and the quote the claim relies on. A claim whose quote is not in its source is deleted before you see it.' },
  { key: 'shock', icon: 'zap', title: 'Test it with news', where: 'News feed',
    text: 'Add a headline, upload a PDF, or use a ready-made shock: an RBI rate hike, a fraud rumour, a poisoned document. Then re-run.' },
  { key: 'change', icon: 'history', title: 'See what changed', where: 'What changed card',
    text: 'Satya compares the new run with the last one and says why the number moved, or why it ignored the news.' },
  { key: 'book', icon: 'pie', title: 'Follow the paper portfolio', where: 'Paper portfolio',
    text: 'When there is an edge, Satya sizes a paper position inside hard risk limits and stress-tests it. No real money, no real trades.' },
]

const ENGINE = [
  ['Researcher', 'live NSE prices, fundamentals, results and news'],
  ['Gatekeeper', 'code, not AI: quarantines hidden instructions, flags hype, holds back unconfirmed claims'],
  ['Bull, Bear and Skeptic', 'argue using accepted evidence only'],
  ['Citation checker', 'deletes any claim its source does not support'],
  ['Judge', 'commits to a probability, blended with a statistical model'],
  ['Risk manager', 'sizes and stress-tests the paper portfolio'],
]

export function Journey({ done, hasStock, onStart, onShock }) {
  return (
    <div className="journey">
      <p className="muted small">Seven steps from a stock name to a forecast you can check.</p>
      <ol className="journey-steps">
        {STEPS.map((s, i) => (
          <li key={s.key} className={done.has(s.key) ? 'done' : ''}>
            <span className="j-num" aria-hidden="true">{done.has(s.key) ? <Icon name="check" size={13} /> : i + 1}</span>
            <div>
              <h3><Icon name={s.icon} />{s.title}{done.has(s.key) && <span className="j-done">Done</span>}</h3>
              <p>{s.text}</p>
              <small className="muted">Where: {s.where}</small>
            </div>
          </li>
        ))}
      </ol>
      <div className="row gap">
        {hasStock
          ? <button type="button" onClick={onShock}>Try a news shock</button>
          : <button type="button" onClick={onStart}>Start with Reliance</button>}
      </div>
      <h3 className="j-engine-title">Behind the scenes</h3>
      <dl className="j-engine">
        {ENGINE.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
    </div>
  )
}
