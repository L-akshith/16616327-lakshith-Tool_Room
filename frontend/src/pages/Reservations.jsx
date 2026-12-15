import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, queryString } from '../api'
import { Alert, CalBadge, Card, EmptyRow, Field, Modal, Pill, StatusPill, btnPrimary, btnSecondary, btnSmall, fmtDateTime, inputClass } from '../components/ui'

const TABS = [
  ['ACTIVE', 'Upcoming / active'],
  ['FULFILLED', 'Fulfilled'],
  ['CANCELLED', 'Cancelled'],
  ['ALL', 'All'],
]

export default function Reservations({ canManage = false }) {
  const [tab, setTab] = useState('ACTIVE')
  const [items, setItems] = useState([])
  const [gauges, setGauges] = useState([])
  const [employees, setEmployees] = useState([])
  const [jobs, setJobs] = useState([])
  const [meta, setMeta] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState(null)
  const [form, setForm] = useState({ code: '', employee: '', job_no: '', reserved_for_date: '', notes: '' })
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [cancelTarget, setCancelTarget] = useState(null)
  const [cancelReason, setCancelReason] = useState('')
  const [cancelError, setCancelError] = useState('')
  const [cancelling, setCancelling] = useState(false)

  const loadRefs = useCallback(async () => {
    try {
      const [m, e, j, g] = await Promise.all([api('/meta'), api('/employees'), api('/jobs'), api('/gauges')])
      setMeta(m)
      setEmployees(e.items)
      setJobs(j.items.filter((x) => x.active))
      // Only calibrated, available gauges can be reserved (expired ones are blocked server-side too).
      setGauges(g.items.filter((x) => x.status === 'AVAILABLE' && ['VALID', 'DUE_SOON'].includes(x.calibration_state)))
    } catch (err) {
      setError(err.message)
    }
  }, [])

  const loadReservations = useCallback(async () => {
    try {
      const res = await api(`/reservations${queryString({ status: tab })}`)
      setItems(res.items)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [tab])

  useEffect(() => { loadRefs() }, [loadRefs])
  useEffect(() => { loadReservations() }, [loadReservations])

  const setField = (key, value) => setForm((f) => ({ ...f, [key]: value }))

  const submit = async (e) => {
    e.preventDefault()
    setFormError('')
    setSaving(true)
    try {
      if (!form.code) throw new Error('Select an available gauge to reserve.')
      if (!form.employee) throw new Error('Select the operator the gauge is reserved for.')
      if (!form.reserved_for_date) throw new Error('Choose the date the gauge is needed (today or later).')
      const res = await api('/reservations', {
        method: 'POST',
        body: {
          code: form.code,
          employee: form.employee,
          job_no: form.job_no || null,
          reserved_for_date: form.reserved_for_date,
          notes: form.notes.trim() || null,
        },
      })
      setNotice({ type: 'success', text: res.message })
      setForm({ code: '', employee: '', job_no: '', reserved_for_date: '', notes: '' })
      setTab('ACTIVE')
      await Promise.all([loadReservations(), loadRefs()])
    } catch (err) {
      setFormError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const openCancel = (res) => {
    setCancelTarget(res)
    setCancelReason('')
    setCancelError('')
  }

  const submitCancel = async (e) => {
    e.preventDefault()
    setCancelError('')
    setCancelling(true)
    try {
      const res = await api(`/reservations/${cancelTarget.id}/cancel`, { method: 'POST', body: { reason: cancelReason.trim() } })
      setNotice({ type: 'success', text: res.message })
      setCancelTarget(null)
      await Promise.all([loadReservations(), loadRefs()])
    } catch (err) {
      setCancelError(err.message)
    } finally {
      setCancelling(false)
    }
  }

  const reserveOptions = useMemo(() => gauges, [gauges])
  const minDate = meta?.business_date || ''

  return (
    <div className="space-y-4">
      {notice && <Alert type={notice.type} onClose={() => setNotice(null)}>{notice.text}</Alert>}
      {error && <Alert type="error" title="Reservation error">{error}</Alert>}

      <div className="grid gap-5 xl:grid-cols-3">
        <Card title="New reservation" subtitle="Only Available, calibrated gauges can be reserved">
          <form onSubmit={submit} className="space-y-3">
            {formError && <Alert type="error">{formError}</Alert>}
            <Field label="Gauge" hint={reserveOptions.length === 0 ? 'No available gauges right now.' : 'Expired gauges are never offered.'}>
              <select className={inputClass} value={form.code} onChange={(e) => setField('code', e.target.value)}>
                <option value="">Select available gauge…</option>
                {reserveOptions.map((g) => (
                  <option key={g.gauge_id} value={g.gauge_id}>
                    {g.gauge_id} · {g.description} · exp {g.calibration_expiry} {g.calibration_state === 'DUE_SOON' ? '(due soon)' : ''}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Reserve for operator" hint="Inactive operators cannot reserve.">
              <select className={inputClass} value={form.employee} onChange={(e) => setField('employee', e.target.value)}>
                <option value="">Select operator…</option>
                {employees.map((emp) => (
                  <option key={emp.badge} value={emp.badge} disabled={!emp.active}>
                    {emp.name} ({emp.badge}){emp.active ? '' : ' — inactive'}
                  </option>
                ))}
              </select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Job (optional)">
                <select className={inputClass} value={form.job_no} onChange={(e) => setField('job_no', e.target.value)}>
                  <option value="">No job</option>
                  {jobs.map((j) => (
                    <option key={j.job_no} value={j.job_no}>{j.job_no} · {j.machine}</option>
                  ))}
                </select>
              </Field>
              <Field label="Needed on" hint={minDate ? `Today is ${minDate} (IST)` : ''}>
                <input type="date" className={inputClass} min={minDate} value={form.reserved_for_date} onChange={(e) => setField('reserved_for_date', e.target.value)} />
              </Field>
            </div>
            <Field label="Notes (optional)">
              <input className={inputClass} value={form.notes} onChange={(e) => setField('notes', e.target.value)} placeholder="e.g. For setup on M17" />
            </Field>
            <button type="submit" className={`${btnPrimary} w-full`} disabled={saving}>{saving ? 'Reserving…' : 'Reserve gauge'}</button>
          </form>
        </Card>

        <Card
          title="Reservations"
          subtitle="A gauge can hold only one active reservation · issuing to the reserving operator fulfils it"
          className="xl:col-span-2"
          right={
            <div className="flex flex-wrap gap-1">
              {TABS.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => setTab(value)}
                  className={`rounded-md px-2.5 py-1.5 text-xs font-semibold ${tab === value ? 'bg-slate-800 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'}`}
                >
                  {label}
                </button>
              ))}
            </div>
          }
          bodyClassName="overflow-x-auto"
        >
          <table className="w-full min-w-[920px] text-left text-sm">
            <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2">Gauge</th>
                <th className="px-3 py-2">Reserved for</th>
                <th className="px-3 py-2">Job</th>
                <th className="px-3 py-2">Needed on</th>
                <th className="px-3 py-2">Calibration</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Notes</th>
                <th className="px-3 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.length === 0 && <EmptyRow colSpan={8}>No reservations in this view.</EmptyRow>}
              {items.map((r) => (
                <tr key={r.id} className={r.status === 'ACTIVE' ? '' : 'text-slate-500'}>
                  <td className="px-3 py-3">
                    <div className="font-semibold text-slate-800">{r.gauge_id}</div>
                    <div className="text-xs text-slate-500">{r.description} · {r.serial_number}</div>
                  </td>
                  <td className="px-3 py-3">
                    {r.name} <span className="text-xs text-slate-500">{r.badge}</span>
                    {r.status === 'ACTIVE' && !r.employee_active && <Pill tone="rose" className="ml-1">Inactive</Pill>}
                  </td>
                  <td className="px-3 py-3 text-slate-700">{r.job_no || '—'}{r.job_machine ? <span className="text-xs text-slate-500"> · {r.job_machine}</span> : null}</td>
                  <td className="px-3 py-3 tabular-nums font-medium text-slate-800">{r.reserved_for_date}</td>
                  <td className="px-3 py-3"><CalBadge state={r.calibration_state} /></td>
                  <td className="px-3 py-3"><StatusPill status={r.status} /></td>
                  <td className="px-3 py-3 text-xs text-slate-600">
                    {r.notes || '—'}
                    <div className="mt-0.5 text-[11px] text-slate-400">Created {fmtDateTime(r.created_at)}</div>
                  </td>
                  <td className="px-3 py-3 text-right">
                    {r.status === 'ACTIVE' && (canManage ? (
                      <button type="button" className={btnSmall} onClick={() => openCancel(r)}>Cancel</button>
                    ) : (
                      <span className="text-[11px] text-slate-400">Supervisor only</span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>

      {cancelTarget && (
        <Modal title={`Cancel reservation #${cancelTarget.id} — ${cancelTarget.gauge_id}`} onClose={() => { if (!cancelling) setCancelTarget(null) }}>
          <form onSubmit={submitCancel} className="space-y-4">
            {cancelError && <Alert type="error">{cancelError}</Alert>}
            <p className="text-sm text-slate-600">
              This releases <span className="font-semibold text-slate-800">{cancelTarget.gauge_id}</span> (reserved for {cancelTarget.name} on {cancelTarget.reserved_for_date}) back to Available.
              The cancellation is recorded in the audit trail with your reason.
            </p>
            <Field label="Reason for cancellation (required)">
              <textarea className={`${inputClass} min-h-[80px]`} value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} placeholder="e.g. Job J-5503 postponed; gauge no longer needed" />
            </Field>
            <div className="flex justify-end gap-2">
              <button type="button" className={btnSecondary} onClick={() => setCancelTarget(null)} disabled={cancelling}>Keep reservation</button>
              <button type="submit" className={`${btnPrimary} !bg-rose-600 hover:!bg-rose-700`} disabled={cancelling}>{cancelling ? 'Cancelling…' : 'Cancel reservation'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
