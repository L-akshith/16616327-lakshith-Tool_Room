import { useCallback, useEffect, useState } from 'react'
import { api, queryString } from '../api'
import { Alert, CalBadge, Card, EmptyRow, Field, Modal, Pill, StatusPill, btnPrimary, btnSecondary, btnSmall, inputClass } from '../components/ui'

const STATUS_FILTERS = [
  ['', 'All gauges'],
  ['AVAILABLE', 'Available'],
  ['ISSUED', 'Issued'],
  ['RESERVED', 'Reserved'],
  ['CALIBRATION', 'Calibration'],
  ['DAMAGED', 'Damaged'],
  ['DUE_SOON', 'Calibration due soon'],
  ['EXPIRED', 'Expired'],
]

const emptyAdd = { gauge_id: '', description: '', serial_number: '', calibration_expiry: '', calibration_sent_date: '', status: 'AVAILABLE' }

export default function Gauges({ canManage = false }) {
  const [items, setItems] = useState([])
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState(null)
  const [modal, setModal] = useState(null) // { mode: 'add' | 'edit', gauge? }
  const [form, setForm] = useState(emptyAdd)
  const [reason, setReason] = useState('')
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    try {
      const res = await api(`/gauges${queryString({ search, status: statusFilter })}`)
      setItems(res.items)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [search, statusFilter])

  useEffect(() => {
    const t = setTimeout(load, 200)
    return () => clearTimeout(t)
  }, [load])

  const openAdd = () => {
    setForm(emptyAdd)
    setReason('')
    setFormError('')
    setModal({ mode: 'add' })
  }

  const openEdit = (g) => {
    setForm({
      gauge_id: g.gauge_id,
      description: g.description,
      serial_number: g.serial_number,
      calibration_expiry: g.calibration_expiry || '',
      calibration_sent_date: g.calibration_sent_date || '',
      status: ['AVAILABLE', 'CALIBRATION', 'DAMAGED'].includes(g.status) ? g.status : g.status,
    })
    setReason('')
    setFormError('')
    setModal({ mode: 'edit', gauge: g })
  }

  const closeModal = () => { if (!saving) setModal(null) }
  const setField = (key, value) => setForm((f) => ({ ...f, [key]: value }))

  const submit = async (e) => {
    e.preventDefault()
    setFormError('')
    setSaving(true)
    try {
      if (modal.mode === 'add') {
        if (!form.gauge_id.trim() || !form.description.trim() || !form.serial_number.trim()) {
          throw new Error('Gauge ID, description and serial number are required.')
        }
        const res = await api('/gauges', {
          method: 'POST',
          body: {
            gauge_id: form.gauge_id.trim(),
            description: form.description.trim(),
            serial_number: form.serial_number.trim(),
            calibration_expiry: form.calibration_expiry || null,
            calibration_sent_date: form.calibration_sent_date || null,
            status: form.status,
          },
        })
        setNotice({ type: 'success', text: res.message })
      } else {
        const g = modal.gauge
        const editableStatus = ['AVAILABLE', 'CALIBRATION', 'DAMAGED'].includes(g.status)
        const body = {
          description: form.description.trim(),
          serial_number: form.serial_number.trim(),
          calibration_expiry: form.calibration_expiry || null,
          calibration_sent_date: form.calibration_sent_date || null,
          reason: reason.trim(),
        }
        if (editableStatus) body.status = form.status
        const res = await api(`/gauges/${g.id}`, { method: 'PATCH', body })
        setNotice({ type: 'success', text: res.message })
      }
      setModal(null)
      load()
    } catch (err) {
      setFormError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const editing = modal?.mode === 'edit' ? modal.gauge : null
  const statusLocked = editing && !['AVAILABLE', 'CALIBRATION', 'DAMAGED'].includes(editing.status)

  return (
    <div className="space-y-4">
      {notice && <Alert type={notice.type} onClose={() => setNotice(null)}>{notice.text}</Alert>}
      {error && <Alert type="error" title="Could not load gauges">{error}</Alert>}

      <Card
        title={`Gauge register (${items.length})`}
        subtitle="Searchable inventory · calibration dates valid through the whole stated day (IST) · due-soon window is 7 days"
        right={canManage ? <button type="button" className={btnPrimary} onClick={openAdd}>+ Add gauge</button> : <span className="text-xs text-slate-500">Supervisor role required to add or correct gauges</span>}
        bodyClassName="p-0"
      >
        <div className="flex flex-col gap-2 border-b border-slate-200 p-3 sm:flex-row">
          <input
            className={`${inputClass} sm:max-w-md`}
            placeholder="Search gauge ID, description, serial, holder…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select className={`${inputClass} sm:max-w-xs`} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            {STATUS_FILTERS.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1080px] text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2.5">Gauge</th>
                <th className="px-3 py-2.5">Serial no.</th>
                <th className="px-3 py-2.5">Calibration expiry</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Holder / reservation</th>
                <th className="px-3 py-2.5">Flags</th>
                <th className="px-3 py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.length === 0 && <EmptyRow colSpan={7}>No gauges match the current filter.</EmptyRow>}
              {items.map((g) => (
                <tr key={g.id} className={g.flags.some((f) => f.severity === 'critical') ? 'bg-rose-50/40' : ''}>
                  <td className="px-3 py-3">
                    <div className="font-semibold text-slate-800">{g.gauge_id}</div>
                    <div className="text-xs text-slate-500">{g.description}</div>
                  </td>
                  <td className="px-3 py-3 font-mono text-xs text-slate-700">{g.serial_number}</td>
                  <td className="px-3 py-3">
                    <div className="tabular-nums text-slate-800">{g.calibration_expiry || '—'}</div>
                    <div className="mt-1"><CalBadge state={g.calibration_state} days={g.days_to_expiry} /></div>
                    {g.calibration_sent_date && <div className="mt-1 text-xs text-slate-500">Sent: {g.calibration_sent_date}</div>}
                  </td>
                  <td className="px-3 py-3"><StatusPill status={g.status} /></td>
                  <td className="px-3 py-3 text-xs text-slate-600">
                    {g.issued_to && (
                      <div>
                        <span className="font-semibold text-slate-800">{g.issued_to.name}</span> ({g.issued_to.badge})
                        {!g.issued_to.employee_active && <Pill tone="rose" className="ml-1">Inactive</Pill>}
                        <div>{g.issued_to.job_no ? `Job ${g.issued_to.job_no}` : 'No job recorded'}</div>
                      </div>
                    )}
                    {g.reservation && (
                      <div>
                        Reserved for <span className="font-semibold text-slate-800">{g.reservation.name}</span> ({g.reservation.badge})
                        <div>on {g.reservation.reserved_for_date}{g.reservation.job_no ? ` · ${g.reservation.job_no}` : ''}</div>
                      </div>
                    )}
                    {!g.issued_to && !g.reservation && <span className="text-slate-400">—</span>}
                  </td>
                  <td className="px-3 py-3">
                    {g.flags.length === 0 ? (
                      <span className="text-xs text-slate-400">None</span>
                    ) : (
                      g.flags.map((f) => (
                        <div key={f.code} className={`mb-0.5 text-xs font-medium ${f.severity === 'critical' ? 'text-rose-700' : 'text-amber-700'}`}>{f.message}</div>
                      ))
                    )}
                  </td>
                  <td className="px-3 py-3 text-right">
                    {canManage ? (
                      <button type="button" className={btnSmall} onClick={() => openEdit(g)}>Edit / correct</button>
                    ) : (
                      <span className="text-xs text-slate-400">View only</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {modal && (
        <Modal title={modal.mode === 'add' ? 'Add gauge' : `Edit / correct ${editing.gauge_id}`} onClose={closeModal} wide>
          <form onSubmit={submit} className="space-y-4">
            {formError && <Alert type="error">{formError}</Alert>}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Gauge ID">
                <input className={inputClass} value={form.gauge_id} onChange={(e) => setField('gauge_id', e.target.value)} disabled={modal.mode === 'edit'} placeholder="e.g. G-006" />
              </Field>
              <Field label="Serial number">
                <input className={inputClass} value={form.serial_number} onChange={(e) => setField('serial_number', e.target.value)} placeholder="e.g. VC-2231" />
              </Field>
              <Field label="Description" className="sm:col-span-2">
                <input className={inputClass} value={form.description} onChange={(e) => setField('description', e.target.value)} placeholder="e.g. Vernier caliper" />
              </Field>
              <Field label="Calibration expiry date" hint="Valid through the entire stated date (IST). Blank until recalibrated.">
                <input type="date" className={inputClass} value={form.calibration_expiry} onChange={(e) => setField('calibration_expiry', e.target.value)} />
              </Field>
              <Field label="Calibration sent date" hint="Used while the gauge is in calibration.">
                <input type="date" className={inputClass} value={form.calibration_sent_date} onChange={(e) => setField('calibration_sent_date', e.target.value)} />
              </Field>
              <Field
                label="Status"
                hint={statusLocked ? 'Issued/Reserved gauges change status only through Return / Reservation flows. Other fields can still be corrected.' : 'Corrections are audited. Setting Available requires a calibration expiry date.'}
                className="sm:col-span-2"
              >
                <select className={inputClass} value={form.status} onChange={(e) => setField('status', e.target.value)} disabled={statusLocked}>
                  {statusLocked && <option value={form.status}>{form.status} (locked)</option>}
                  <option value="AVAILABLE">Available</option>
                  <option value="CALIBRATION">Calibration (sent for calibration)</option>
                  <option value="DAMAGED">Damaged</option>
                </select>
              </Field>
              {modal.mode === 'edit' && (
                <Field label="Reason for correction (required, stored in audit trail)" className="sm:col-span-2">
                  <textarea className={`${inputClass} min-h-[70px]`} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Returned from calibration — certificate no. 12345, next due 2027-05-10" />
                </Field>
              )}
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" className={btnSecondary} onClick={closeModal} disabled={saving}>Cancel</button>
              <button type="submit" className={btnPrimary} disabled={saving}>{saving ? 'Saving…' : modal.mode === 'add' ? 'Add gauge' : 'Save correction'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
