import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, queryString } from '../api'
import { Alert, Card, EmptyRow, Field, Modal, Pill, StatusPill, btnPrimary, btnSecondary, btnSmall, fmtDateTime, inputClass, titleCase } from '../components/ui'

function actionTone(action) {
  if (action.startsWith('ISSUE')) return 'sky'
  if (action.startsWith('RETURN')) return 'emerald'
  if (action.startsWith('RESERVE')) return 'violet'
  if (action.startsWith('UNDO')) return 'rose'
  if (action.startsWith('CORRECTION')) return 'amber'
  if (action.startsWith('CANCEL')) return 'slate'
  return 'slate'
}

const EMPTY_FILTERS = { action: '', operator: '', user: '', q: '', date_from: '', date_to: '' }

export default function Audit({ canManage = false }) {
  const [tab, setTab] = useState('audit')
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [audit, setAudit] = useState({ items: [], count: 0, actions: [] })
  const [ledger, setLedger] = useState([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState(null)
  const [undoTarget, setUndoTarget] = useState(null)
  const [undoReason, setUndoReason] = useState('')
  const [undoError, setUndoError] = useState('')
  const [undoing, setUndoing] = useState(false)

  const loadAudit = useCallback(async () => {
    try {
      const res = await api(`/audit${queryString(filters)}`)
      setAudit(res)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [filters])

  const loadLedger = useCallback(async () => {
    try {
      const res = await api('/transactions?limit=300')
      setLedger(res.items)
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    const t = setTimeout(loadAudit, 200)
    return () => clearTimeout(t)
  }, [loadAudit])

  useEffect(() => { loadLedger() }, [loadLedger])

  const setFilter = (key, value) => setFilters((f) => ({ ...f, [key]: value }))
  const hasFilters = useMemo(() => Object.values(filters).some((v) => String(v).trim() !== ''), [filters])

  const openUndo = (txn) => {
    setUndoTarget(txn)
    setUndoReason('')
    setUndoError('')
  }

  const submitUndo = async (e) => {
    e.preventDefault()
    setUndoError('')
    setUndoing(true)
    try {
      const res = await api(`/transactions/${undoTarget.id}/undo`, { method: 'POST', body: { reason: undoReason.trim() } })
      setNotice({ type: 'success', text: res.message })
      setUndoTarget(null)
      await Promise.all([loadLedger(), loadAudit()])
    } catch (err) {
      setUndoError(err.message)
    } finally {
      setUndoing(false)
    }
  }

  return (
    <div className="space-y-4">
      {notice && <Alert type={notice.type} onClose={() => setNotice(null)}>{notice.text}</Alert>}
      {error && <Alert type="error" title="Could not load the audit trail">{error}</Alert>}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-slate-300 bg-white p-1 shadow-sm">
          {[
            ['audit', 'Audit log'],
            ['ledger', 'Transaction ledger & undo'],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={`rounded-md px-4 py-2 text-sm font-semibold ${tab === key ? 'bg-slate-800 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="text-xs text-slate-500">Append-only. Records are never edited or deleted — corrections and undo create new entries.</p>
      </div>

      {tab === 'audit' && (
        <Card
          title={`Audit history (${audit.count} record${audit.count === 1 ? '' : 's'})`}
          subtitle="Newest first · timestamps in IST"
          right={hasFilters ? <button type="button" className={btnSecondary} onClick={() => setFilters(EMPTY_FILTERS)}>Clear filters</button> : null}
          bodyClassName="p-0"
        >
          <div className="grid gap-3 border-b border-slate-200 bg-slate-50 p-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <Field label="Action">
              <select className={inputClass} value={filters.action} onChange={(e) => setFilter('action', e.target.value)}>
                <option value="">All actions</option>
                {audit.actions.map((a) => (
                  <option key={a} value={a}>{a}</option>
                ))}
              </select>
            </Field>
            <Field label="Operator">
              <input className={inputClass} placeholder="Name or badge" value={filters.operator} onChange={(e) => setFilter('operator', e.target.value)} />
            </Field>
            <Field label="User">
              <input className={inputClass} placeholder="e.g. Tool Room Clerk" value={filters.user} onChange={(e) => setFilter('user', e.target.value)} />
            </Field>
            <Field label="Search item / details / reason">
              <input className={inputClass} placeholder="e.g. G-003, T-101, calibration" value={filters.q} onChange={(e) => setFilter('q', e.target.value)} />
            </Field>
            <Field label="From date">
              <input type="date" className={inputClass} value={filters.date_from} onChange={(e) => setFilter('date_from', e.target.value)} />
            </Field>
            <Field label="To date">
              <input type="date" className={inputClass} value={filters.date_to} onChange={(e) => setFilter('date_to', e.target.value)} />
            </Field>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1150px] text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-3 py-2.5">Timestamp (IST)</th>
                  <th className="px-3 py-2.5">User</th>
                  <th className="px-3 py-2.5">Operator</th>
                  <th className="px-3 py-2.5">Item</th>
                  <th className="px-3 py-2.5">Action</th>
                  <th className="px-3 py-2.5">Reason</th>
                  <th className="px-3 py-2.5">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {audit.items.length === 0 && <EmptyRow colSpan={7}>No audit entries match the filters.</EmptyRow>}
                {audit.items.map((row) => (
                  <tr key={row.id} className="align-top">
                    <td className="whitespace-nowrap px-3 py-2.5 text-xs tabular-nums text-slate-600">{fmtDateTime(row.timestamp)}</td>
                    <td className="px-3 py-2.5 text-xs text-slate-700">{row.user}</td>
                    <td className="px-3 py-2.5 text-xs font-medium text-slate-800">{row.operator}</td>
                    <td className="px-3 py-2.5 text-xs font-medium text-slate-800">{row.item}</td>
                    <td className="px-3 py-2.5"><Pill tone={actionTone(row.action)}>{row.action}</Pill></td>
                    <td className="px-3 py-2.5 text-xs text-slate-600">{row.reason || <span className="text-slate-400">—</span>}</td>
                    <td className="px-3 py-2.5 text-xs text-slate-600">{row.details || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {tab === 'ledger' && (
        <Card
          title={`Transaction ledger (${ledger.length})`}
          subtitle="Issues, returns and compensating undo entries · reverse a mistake with Undo instead of deleting it"
          bodyClassName="overflow-x-auto"
        >
          <table className="w-full min-w-[1250px] text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2.5">#</th>
                <th className="px-3 py-2.5">Timestamp (IST)</th>
                <th className="px-3 py-2.5">Type</th>
                <th className="px-3 py-2.5">Item</th>
                <th className="px-3 py-2.5">Operator</th>
                <th className="px-3 py-2.5">Qty / breakdown</th>
                <th className="px-3 py-2.5">Job</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Notes / reason</th>
                <th className="px-3 py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {ledger.length === 0 && <EmptyRow colSpan={10}>No transactions recorded yet.</EmptyRow>}
              {ledger.map((t) => (
                <tr key={t.id} className={`align-top ${t.status === 'UNDONE' ? 'bg-slate-50 text-slate-400' : ''}`}>
                  <td className="px-3 py-2.5 text-xs font-semibold tabular-nums text-slate-700">#{t.id}</td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-xs tabular-nums text-slate-600">{fmtDateTime(t.created_at)}</td>
                  <td className="px-3 py-2.5">
                    <Pill tone={t.txn_type === 'ISSUE' ? 'sky' : t.txn_type === 'RETURN' ? 'emerald' : 'rose'}>{t.txn_type}</Pill>
                    <span className="ml-1 text-[11px] text-slate-500">{titleCase(t.item_type)}</span>
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="text-xs font-semibold text-slate-800">{t.item_code}</div>
                    <div className="text-[11px] text-slate-500">{t.item_label}</div>
                  </td>
                  <td className="px-3 py-2.5 text-xs text-slate-700">
                    {t.operator}
                    {!t.operator_active && t.txn_type === 'ISSUE' && <Pill tone="rose" className="ml-1">Inactive</Pill>}
                  </td>
                  <td className="px-3 py-2.5 text-xs text-slate-700">
                    {t.qty}
                    {t.breakdown && (
                      <div className="text-[11px] text-slate-500">good {t.breakdown.good} · worn {t.breakdown.worn} · consumed {t.breakdown.consumed}</div>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-xs text-slate-700">{t.job_no || '—'}</td>
                  <td className="px-3 py-2.5">
                    <Pill tone={t.status === 'ACTIVE' ? 'emerald' : 'rose'}>{titleCase(t.status)}</Pill>
                    {t.reverses_id && <div className="mt-0.5 text-[11px] text-slate-500">reverses #{t.reverses_id}</div>}
                  </td>
                  <td className="max-w-[260px] px-3 py-2.5 text-xs text-slate-600">
                    {t.notes || '—'}
                    <div className="mt-0.5 text-[11px] text-slate-400">{t.summary}</div>
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    {t.undoable ? (
                      canManage ? (
                        <button type="button" className={btnSmall} onClick={() => openUndo(t)}>Undo…</button>
                      ) : (
                        <span className="text-[11px] text-slate-400">Supervisor only</span>
                      )
                    ) : (
                      <span className="text-[11px] text-slate-400">{t.txn_type === 'UNDO' ? 'compensating entry' : '—'}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {undoTarget && (
        <Modal title={`Undo transaction #${undoTarget.id} — ${undoTarget.summary}`} onClose={() => { if (!undoing) setUndoTarget(null) }}>
          <form onSubmit={submitUndo} className="space-y-4">
            {undoError && <Alert type="error">{undoError}</Alert>}
            <div className="rounded-md border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
              <div><span className="font-semibold">Action:</span> {undoTarget.txn_type} {undoTarget.item_type} · {undoTarget.item_label}</div>
              <div><span className="font-semibold">Operator:</span> {undoTarget.operator} · <span className="font-semibold">Qty:</span> {undoTarget.qty}</div>
              <div><span className="font-semibold">Recorded:</span> {fmtDateTime(undoTarget.created_at)} by {undoTarget.actor}</div>
            </div>
            <p className="text-sm text-slate-600">
              The original entry is kept and marked <span className="font-semibold">UNDONE</span>. A new compensating entry and an audit record will be created instead of deleting anything.
            </p>
            <Field label="Reason for undo (required)">
              <textarea className={`${inputClass} min-h-[80px]`} value={undoReason} onChange={(e) => setUndoReason(e.target.value)} placeholder="e.g. Scanned wrong badge — Meena returned the gauge, not Ravi" />
            </Field>
            <div className="flex justify-end gap-2">
              <button type="button" className={btnSecondary} onClick={() => setUndoTarget(null)} disabled={undoing}>Keep as is</button>
              <button type="submit" className={`${btnPrimary} !bg-rose-600 hover:!bg-rose-700`} disabled={undoing}>{undoing ? 'Undoing…' : 'Undo with compensating entry'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
