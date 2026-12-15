import { useCallback, useEffect, useState } from 'react'
import { api, queryString } from '../api'
import { Alert, Card, EmptyRow, Field, Modal, Pill, btnPrimary, btnSecondary, btnSmall, inputClass } from '../components/ui'

const emptyAdd = { tool_id: '', description: '', stock: '', min_stock: '' }

export default function Tools({ canManage = false }) {
  const [items, setItems] = useState([])
  const [search, setSearch] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState(null)
  const [modal, setModal] = useState(null) // { mode: 'add' | 'edit', tool? }
  const [form, setForm] = useState(emptyAdd)
  const [reason, setReason] = useState('')
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    try {
      const res = await api(`/cutting-tools${queryString({ search })}`)
      setItems(res.items)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [search])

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

  const openEdit = (t) => {
    setForm({ tool_id: t.tool_id, description: t.description, stock: String(t.stock), min_stock: String(t.min_stock) })
    setReason('')
    setFormError('')
    setModal({ mode: 'edit', tool: t })
  }

  const closeModal = () => { if (!saving) setModal(null) }
  const setField = (key, value) => setForm((f) => ({ ...f, [key]: value }))

  const submit = async (e) => {
    e.preventDefault()
    setFormError('')
    setSaving(true)
    try {
      if (modal.mode === 'add') {
        if (!form.tool_id.trim() || !form.description.trim()) throw new Error('Tool ID and description are required.')
        const stock = Number(form.stock)
        const minStock = Number(form.min_stock)
        if (form.stock === '' || !Number.isInteger(stock) || stock < 0) throw new Error('Opening stock must be a whole number ≥ 0.')
        if (form.min_stock === '' || !Number.isInteger(minStock) || minStock < 0) throw new Error('Minimum stock must be a whole number ≥ 0.')
        const res = await api('/cutting-tools', {
          method: 'POST',
          body: { tool_id: form.tool_id.trim(), description: form.description.trim(), stock, min_stock: minStock },
        })
        setNotice({ type: 'success', text: res.message })
      } else {
        const t = modal.tool
        const body = { description: form.description.trim(), min_stock: Number(form.min_stock), reason: reason.trim() }
        const newStock = Number(form.stock)
        if (form.stock === '' || !Number.isInteger(newStock) || newStock < 0) throw new Error('Stock must be a whole number ≥ 0.')
        if (newStock !== t.stock) body.new_stock = newStock
        const res = await api(`/cutting-tools/${t.id}`, { method: 'PATCH', body })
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

  const totals = items.reduce((acc, t) => { acc.units += t.stock; acc.low += t.low_stock ? 1 : 0; return acc }, { units: 0, low: 0 })

  return (
    <div className="space-y-4">
      {notice && <Alert type={notice.type} onClose={() => setNotice(null)}>{notice.text}</Alert>}
      {error && <Alert type="error" title="Could not load cutting tools">{error}</Alert>}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Tools tracked</div>
          <div className="mt-1 text-3xl font-bold tabular-nums text-slate-900">{items.length}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Units in stock</div>
          <div className="mt-1 text-3xl font-bold tabular-nums text-slate-900">{totals.units}</div>
        </div>
        <div className={`rounded-lg border bg-white p-4 shadow-sm ${totals.low ? 'border-rose-300 bg-rose-50/40' : 'border-slate-200'}`}>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Low-stock alerts</div>
          <div className={`mt-1 text-3xl font-bold tabular-nums ${totals.low ? 'text-rose-700' : 'text-emerald-700'}`}>{totals.low}</div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Units issued out</div>
          <div className="mt-1 text-3xl font-bold tabular-nums text-slate-900">{items.reduce((a, t) => a + t.outstanding.reduce((b, o) => b + o.qty, 0), 0)}</div>
        </div>
      </div>

      <Card
        title="Cutting tool stock"
        subtitle="Consumables tracked by quantity · Good returns increase stock; Worn/Scrapped and Consumed do not"
        right={canManage ? <button type="button" className={btnPrimary} onClick={openAdd}>+ Add cutting tool</button> : <span className="text-xs text-slate-500">Supervisor role required to add or correct tools</span>}
        bodyClassName="p-0"
      >
        <div className="border-b border-slate-200 p-3">
          <input
            className={`${inputClass} sm:max-w-md`}
            placeholder="Search tool ID or description…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2.5">Tool</th>
                <th className="px-3 py-2.5 text-right">Stock in hand</th>
                <th className="px-3 py-2.5 text-right">Minimum</th>
                <th className="px-3 py-2.5">Stock level</th>
                <th className="px-3 py-2.5">Issued out (operator × qty)</th>
                <th className="px-3 py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.length === 0 && <EmptyRow colSpan={6}>No cutting tools match the search.</EmptyRow>}
              {items.map((t) => (
                <tr key={t.id} className={t.low_stock ? 'bg-rose-50/50' : ''}>
                  <td className="px-3 py-3">
                    <div className="font-semibold text-slate-800">{t.tool_id}</div>
                    <div className="text-xs text-slate-500">{t.description}</div>
                  </td>
                  <td className={`px-3 py-3 text-right text-lg font-bold tabular-nums ${t.low_stock ? 'text-rose-700' : 'text-slate-800'}`}>{t.stock}</td>
                  <td className="px-3 py-3 text-right tabular-nums text-slate-600">{t.min_stock}</td>
                  <td className="px-3 py-3">
                    {t.low_stock ? <Pill tone="rose">LOW STOCK — reorder</Pill> : <Pill tone="emerald">OK</Pill>}
                  </td>
                  <td className="px-3 py-3 text-xs text-slate-600">
                    {t.outstanding.length === 0 ? (
                      <span className="text-slate-400">None issued out</span>
                    ) : (
                      t.outstanding.map((o) => (
                        <div key={o.employee_id} className="mb-0.5">
                          <span className="font-semibold text-slate-800">{o.qty}</span> with {o.name} ({o.badge})
                          {!o.employee_active && <Pill tone="rose" className="ml-1">Inactive</Pill>}
                          {o.job_no ? ` · ${o.job_no}` : ''}
                        </div>
                      ))
                    )}
                  </td>
                  <td className="px-3 py-3 text-right">
                    {canManage ? (
                      <button type="button" className={btnSmall} onClick={() => openEdit(t)}>Edit / correct</button>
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
        <Modal title={modal.mode === 'add' ? 'Add cutting tool' : `Edit / correct ${modal.tool.tool_id}`} onClose={closeModal}>
          <form onSubmit={submit} className="space-y-4">
            {formError && <Alert type="error">{formError}</Alert>}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Tool ID">
                <input className={inputClass} value={form.tool_id} onChange={(e) => setField('tool_id', e.target.value)} disabled={modal.mode === 'edit'} placeholder="e.g. T-105" />
              </Field>
              <Field label="Description">
                <input className={inputClass} value={form.description} onChange={(e) => setField('description', e.target.value)} placeholder="e.g. End mill 10 mm" />
              </Field>
              <Field
                label={modal.mode === 'add' ? 'Opening stock (on hand)' : 'Stock in hand (physical count)'}
                hint={modal.mode === 'edit' ? 'Only change this to correct the count; the adjustment is audited.' : ''}
              >
                <input type="number" min="0" step="1" className={inputClass} value={form.stock} onChange={(e) => setField('stock', e.target.value)} />
              </Field>
              <Field label="Minimum stock (alert level)">
                <input type="number" min="0" step="1" className={inputClass} value={form.min_stock} onChange={(e) => setField('min_stock', e.target.value)} />
              </Field>
              {modal.mode === 'edit' && (
                <Field label="Reason for correction (required, stored in audit trail)" className="sm:col-span-2">
                  <textarea className={`${inputClass} min-h-[70px]`} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Physical stock count on 2026-11-10 — 2 damaged pieces written off" />
                </Field>
              )}
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" className={btnSecondary} onClick={closeModal} disabled={saving}>Cancel</button>
              <button type="submit" className={btnPrimary} disabled={saving}>{saving ? 'Saving…' : modal.mode === 'add' ? 'Add tool' : 'Save correction'}</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
