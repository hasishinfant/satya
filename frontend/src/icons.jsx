// Satya's icon set: line icons drawn on a 24 px grid with one stroke weight, so every icon matches.
// Icons always sit next to a text label; they are decoration for sighted users and hidden from screen readers.
const P = {
  info: ['M12 11v5', 'M12 7.5h.01', 'circle:12,12,9'],
  history: ['M3.5 12a8.5 8.5 0 1 0 2.6-6.1', 'M3.5 4.5V9H8', 'M12 7.5V12l3 2'],
  clock: ['circle:12,12,9', 'M12 7v5l3.2 2'],
  activity: ['M3 12h4l2.5-6.5 5 13L17 12h4'],
  layers: ['M12 3.5l8.5 4.6L12 12.7 3.5 8.1 12 3.5z', 'M3.5 12.2l8.5 4.6 8.5-4.6', 'M3.5 16.3l8.5 4.6 8.5-4.6'],
  ban: ['circle:12,12,9', 'M5.7 5.7l12.6 12.6'],
  rotate: ['M20 12a8 8 0 1 1-2.4-5.7', 'M20.5 4.5V9H16'],
  trendUp: ['M3 17l6-6 4 4 8-8', 'M15 7h6v6'],
  trendDown: ['M3 7l6 6 4-4 8 8', 'M15 17h6v-6'],
  scale: ['M12 4v16', 'M7.5 20h9', 'M5 7.5h14', 'M5 7.5l-2.8 6a3 3 0 0 0 5.6 0L5 7.5z', 'M19 7.5l-2.8 6a3 3 0 0 0 5.6 0L19 7.5z'],
  volume: ['M4 9.5v5h3.5L12 18V6L7.5 9.5H4z', 'M15.5 9.2a4 4 0 0 1 0 5.6', 'M18.2 6.6a7.8 7.8 0 0 1 0 10.8'],
  stop: ['rect:7,7,10,10,2'],
  upload: ['M12 15.5V4.5', 'M7.5 9L12 4.5 16.5 9', 'M4.5 15v3.5a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5V15'],
  check: ['M5 12.5l4.5 4.5L19 7.5'],
  checkCircle: ['circle:12,12,9', 'M8 12.3l2.8 2.8L16.2 9.6'],
  xCircle: ['circle:12,12,9', 'M9.2 9.2l5.6 5.6', 'M14.8 9.2l-5.6 5.6'],
  shieldCheck: ['M12 3l7.5 3v5.5c0 4.6-3.2 8.2-7.5 9.9-4.3-1.7-7.5-5.3-7.5-9.9V6L12 3z', 'M8.8 12l2.3 2.3 4.2-4.3'],
  shieldX: ['M12 3l7.5 3v5.5c0 4.6-3.2 8.2-7.5 9.9-4.3-1.7-7.5-5.3-7.5-9.9V6L12 3z', 'M9.6 9.6l4.8 4.8', 'M14.4 9.6l-4.8 4.8'],
  alert: ['M10.3 4.2L2.6 17.6A2 2 0 0 0 4.3 20.6h15.4a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0z', 'M12 9.5v4', 'M12 17h.01'],
  megaphone: ['M4 10.5v3a1 1 0 0 0 1 1h2.5L15 19V5L7.5 9.5H5a1 1 0 0 0-1 1z', 'M18.5 9.5a3.5 3.5 0 0 1 0 5', 'M8 14.5l1 5h2.5'],
  network: ['circle:6,6,2.2', 'circle:18,6,2.2', 'circle:12,18,2.2', 'M8.2 6h7.6', 'M7.2 7.9l3.7 8', 'M16.8 7.9l-3.7 8'],
  target: ['circle:12,12,9', 'circle:12,12,5', 'circle:12,12,1'],
  flow: ['circle:5,6,2', 'circle:5,18,2', 'circle:19,12,2', 'M7 6c5 0 5 6 10 6', 'M7 18c5 0 5-6 10-6'],
  zap: ['M13 3L5 13.5h6L10 21l8.5-10.5h-6L13 3z'],
  pie: ['M12 3a9 9 0 1 0 9 9h-9V3z', 'M15 3.5A7 7 0 0 1 20.5 9H15V3.5z'],
  file: ['M14 3.5H7A1.5 1.5 0 0 0 5.5 5v14A1.5 1.5 0 0 0 7 20.5h10a1.5 1.5 0 0 0 1.5-1.5V8L14 3.5z', 'M14 3.5V8h4.5', 'M9 13h6', 'M9 16.5h4'],
  external: ['M14 4.5h5.5V10', 'M19.5 4.5L11 13', 'M18 13.5V18a1.5 1.5 0 0 1-1.5 1.5h-10A1.5 1.5 0 0 1 5 18V8a1.5 1.5 0 0 1 1.5-1.5H11'],
}

export function Icon({ name, size = 16, className = '' }) {
  const parts = P[name]
  if (!parts) return null
  return (
    <svg className={'icon ' + className} data-icon={name} width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {parts.map((d, i) => {
        if (d.startsWith('circle:')) { const [cx, cy, r] = d.slice(7).split(','); return <circle key={i} cx={cx} cy={cy} r={r} /> }
        if (d.startsWith('rect:')) { const [x, y, w, h, rx] = d.slice(5).split(','); return <rect key={i} x={x} y={y} width={w} height={h} rx={rx} /> }
        return <path key={i} d={d} />
      })}
    </svg>
  )
}

export const ICON_NAMES = Object.keys(P)
