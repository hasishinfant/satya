import { createContext, useContext, useEffect, useRef, useState } from 'react'

import { Icon } from './icons'
import { pct } from './lib'

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), ' +
  'textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'

// Keep Tab and Shift+Tab inside an open dialog: wrap from the last control to the first and back.
function trapTab(e, box) {
  const items = [...box.querySelectorAll(FOCUSABLE)]
  if (!items.length) return
  const at = document.activeElement
  const outside = !box.contains(at)
  if (e.shiftKey && (outside || at === items[0] || at?.id === 'drawer-title')) {
    e.preventDefault()
    items[items.length - 1].focus()
  } else if (!e.shiftKey && (outside || at === items[items.length - 1])) {
    e.preventDefault()
    items[0].focus()
  }
}

export function Drawer({ title, open, onClose, children }) {
  const head = useRef()
  const box = useRef()
  useEffect(() => {
    if (!open) return undefined
    const opener = document.activeElement // focus goes back here when the drawer closes
    head.current?.focus()
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
      else if (e.key === 'Tab' && box.current) trapTab(e, box.current)
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus()
    }
  }, [open, onClose])
  if (!open) return null
  return (
    <>
      <div className="scrim" onClick={onClose} aria-hidden="true" />
      <div className="drawer glass-strong" role="dialog" aria-modal="true" aria-labelledby="drawer-title" ref={box}>
        <div className="drawer-head">
          <h2 id="drawer-title" ref={head} tabIndex={-1}>{title}</h2>
          <button type="button" className="text-btn" onClick={onClose}>Close</button>
        </div>
        {children}
      </div>
    </>
  )
}

export function AlertButton({ id, onOpen, children }) {
  const link = useLink([id])
  return <button type="button" className="alert" onClick={() => onOpen(id)} {...link}>{children}</button>
}

export const STATUS = {
  QUARANTINED: { cls: 'red', label: 'Quarantined', icon: 'shieldX' },
  UNVERIFIED: { cls: 'amber', label: 'Unverified', icon: 'alert' },
  HYPE: { cls: 'amber', label: 'Hype', icon: 'megaphone' },
  COORDINATED: { cls: 'red', label: 'Coordinated', icon: 'network' },
}

export function Spark({ series }) {
  if (!series?.length) return null
  const w = 220, h = 48, min = Math.min(...series), max = Math.max(...series)
  const pts = series.map((v, i) => `${(i / (series.length - 1)) * w},${h - ((v - min) / (max - min || 1)) * h}`).join(' ')
  const up = series[series.length - 1] >= series[0]
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className="spark" role="img"
      aria-label={`Price chart: ${up ? 'up' : 'down'} from ₹${series[0]} to ₹${series[series.length - 1]} over the period`}>
      <polyline points={pts} fill="none" stroke={up ? 'var(--ok)' : 'var(--bad)'} strokeWidth="2.2" vectorEffect="non-scaling-stroke" className="spark-line" />
    </svg>
  )
}

export function Gauge({ p }) {
  return (
    <div className="gauge">
      <div className="gauge-track" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p * 100)}
        aria-label={`Probability of beating the NIFTY 50: ${pct(p)}`}>
        <div className="gauge-mid" />
        <div className="gauge-fill" style={{ width: pct(p) }} />
        <div className="gauge-dot" style={{ left: pct(p) }} />
      </div>
      <div className="gauge-labels" aria-hidden="true"><span>Lags NIFTY</span><span>50/50</span><span>Beats NIFTY</span></div>
    </div>
  )
}

export function Cite({ id, onOpen }) {
  return <button type="button" className="cite" onClick={() => onOpen(id)} aria-label={`Show source passage ${id}`}>{id}</button>
}

// Hovering or focusing anything that cites evidence lights that evidence's path in the Evidence Flow.
export const FocusCtx = createContext(() => {})

export function useLink(ids) {
  const setFocus = useContext(FocusCtx)
  const on = () => setFocus(new Set(ids.filter(Boolean)))
  const off = () => setFocus(null)
  return { onMouseEnter: on, onMouseLeave: off, onFocus: on, onBlur: off }
}

export function useCountUp(target, ms = 650) {
  const [v, setV] = useState(target)
  const from = useRef(0.5)
  useEffect(() => {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { setV(target); from.current = target; return undefined }
    const a = from.current, t0 = performance.now()
    let raf
    const tick = (t) => {
      const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3)
      setV(a + (target - a) * e)
      if (k < 1) raf = requestAnimationFrame(tick); else from.current = target
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [target, ms])
  return v
}

export function Claim({ c, onOpen }) {
  const link = useLink([c.evidence_id])
  return (
    <li className="claim" {...link}>
      <span>{c.claim}</span> <Cite id={c.evidence_id} onOpen={onOpen} />
      <div className="quote">“{c.quote}” <span className="muted">· {c.source} · T{c.tier}{c.match !== 'exact' ? ' · near-exact' : ''}</span></div>
    </li>
  )
}

const PHONE = '(max-width: 700px)'
export function useIsPhone() {
  const [phone, setPhone] = useState(() => window.matchMedia?.(PHONE).matches ?? false)
  useEffect(() => {
    const mq = window.matchMedia?.(PHONE)
    if (!mq) return undefined
    const on = (e) => setPhone(e.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  return phone
}

// A card that is open on wide screens and folded (tap to open) on phones.
// `bare` keeps the children's own layout on wide screens instead of wrapping them in a card.
export function Fold({ title, badge, bare, className = '', children }) {
  const phone = useIsPhone()
  const head = <h3>{title}{badge != null && <> <span className="badge">{badge}</span></>}</h3>
  if (!phone) return bare ? children : <section className={'card ' + className}>{head}{children}</section>
  return (
    <details className={'card fold ' + className}>
      <summary>{head}</summary>
      {children}
    </details>
  )
}
