const PILL_TONES = {
  slate: 'bg-slate-100 text-slate-700 ring-slate-500/20',
  emerald: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  sky: 'bg-sky-50 text-sky-700 ring-sky-600/20',
  amber: 'bg-amber-50 text-amber-800 ring-amber-600/25',
  rose: 'bg-rose-50 text-rose-700 ring-rose-600/20',
  violet: 'bg-violet-50 text-violet-700 ring-violet-600/20',
  navy: 'bg-slate-800 text-white ring-slate-700',
}

export function Pill({ tone = 'slate', children, className = '' }) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${PILL_TONES[tone] || PILL_TONES.slate} ${className}`}
    >
      {children}
    </span>
  )
}

const GAUGE_STATUS_TONES = {
  AVAILABLE: 'emerald',
  ISSUED: 'sky',
  RESERVED: 'violet',
  CALIBRATION: 'amber',
  DAMAGED: 'rose',
}

export function StatusPill({ status }) {
  const label = String(status || '')
    .toLowerCase()
    .replace(/(^|\s)\S/g, (c) => c.toUpperCase())
  const tone = GAUGE_STATUS_TONES[status] || (status === 'ACTIVE' ? 'emerald' : status === 'FULFILLED' ? 'sky' : status === 'UNDONE' ? 'rose' : 'slate')
  return <Pill tone={tone}>{label}</Pill>
}

export function CalBadge({ state, days }) {
  if (state === 'VALID') {
    return <Pill tone="emerald">Valid{days != null ? ` · ${days}d left` : ''}</Pill>
  }
  if (state === 'DUE_SOON') {
    return <Pill tone="amber">{days === 0 ? 'Due today' : `Due in ${days}d`}</Pill>
  }
  if (state === 'EXPIRED') {
    const overdue = days != null ? Math.abs(days) : null
    return <Pill tone="rose">Expired{overdue != null ? ` · ${overdue}d ago` : ''}</Pill>
  }
  if (state === 'IN_CALIBRATION') return <Pill tone="slate">In calibration</Pill>
  return <Pill tone="rose">No expiry date</Pill>
}

const ALERT_TONES = {
  success: 'border-emerald-300 bg-emerald-50 text-emerald-900',
  error: 'border-rose-300 bg-rose-50 text-rose-900',
  warning: 'border-amber-300 bg-amber-50 text-amber-900',
  info: 'border-sky-300 bg-sky-50 text-sky-900',
}

export function Alert({ type = 'info', title, children, onClose, className = '' }) {
  return (
    <div role="alert" className={`flex items-start gap-3 rounded-md border px-3 py-2 text-sm ${ALERT_TONES[type] || ALERT_TONES.info} ${className}`}>
      <div className="min-w-0 flex-1">
        {title && <div className="font-semibold">{title}</div>}
        <div className="break-words">{children}</div>
      </div>
      {onClose && (
        <button type="button" onClick={onClose} className="shrink-0 rounded px-1 text-current/60 hover:text-current" aria-label="Dismiss">
          ✕
        </button>
      )}
    </div>
  )
}

export function Card({ title, subtitle, right, children, className = '', bodyClassName = '' }) {
  return (
    <section className={`rounded-lg border border-slate-200 bg-white shadow-sm ${className}`}>
      {(title || right) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
          <div>
            {title && <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-700">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
          </div>
          {right}
        </header>
      )}
      <div className={bodyClassName || 'p-4'}>{children}</div>
    </section>
  )
}

export function Modal({ title, onClose, children, wide = false }) {
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-4 sm:items-center" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose?.() }}>
      <div className={`my-8 w-full ${wide ? 'max-w-2xl' : 'max-w-lg'} rounded-lg bg-white shadow-xl`}>
        <header className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
          <h3 className="text-base font-semibold text-slate-800">{title}</h3>
          <button type="button" onClick={onClose} className="rounded px-2 py-0.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800" aria-label="Close">
            ✕
          </button>
        </header>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

export function Field({ label, hint, children, className = '' }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </label>
  )
}

export const inputClass =
  'w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 placeholder-slate-400 shadow-sm outline-none focus:border-sky-500 focus:ring-2 focus:ring-sky-200 disabled:bg-slate-100 disabled:text-slate-500'

export const btnPrimary =
  'inline-flex items-center justify-center gap-1.5 rounded-md bg-sky-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-sky-700 disabled:cursor-not-allowed disabled:opacity-50'

export const btnSecondary =
  'inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-slate-700 shadow-sm hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50'

export const btnDanger =
  'inline-flex items-center justify-center gap-1.5 rounded-md bg-rose-600 px-3 py-2 text-sm font-semibold text-white shadow-sm hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-50'

export const btnSmall =
  'inline-flex items-center justify-center rounded border border-slate-300 bg-white px-2 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50'

export function fmtDateTime(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return (
    d.toLocaleString('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }) + ' IST'
  )
}

export function titleCase(value) {
  return String(value || '')
    .toLowerCase()
    .replace(/(^|[\s_/-])\S/g, (c) => c.toUpperCase())
}

export function EmptyRow({ colSpan, children }) {
  return (
    <tr>
      <td colSpan={colSpan} className="px-3 py-8 text-center text-sm text-slate-500">
        {children}
      </td>
    </tr>
  )
}
