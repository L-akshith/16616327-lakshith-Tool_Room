import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { Alert, CalBadge, Card, Field, Pill, StatusPill, btnPrimary, btnSecondary, btnSmall, inputClass } from '../components/ui'

const EMPTY_LINE = { kind: '', code: '', description: '', serial: '', heldBy: '', condition: 'AVAILABLE', good: 0, worn: 0, consumed: 0, max: 0 }

export default function Workbench() {
  const [mode, setMode] = useState('issue')
  const [employees, setEmployees] = useState([])
  const [jobs, setJobs] = useState([])
  const [gauges, setGauges] = useState([])
  const [tools, setTools] = useState([])
  const [loadError, setLoadError] = useState('')

  const [operatorText, setOperatorText] = useState('')
  const [operator, setOperator] = useState(null)
  const [operatorError, setOperatorError] = useState('')
  const [jobNo, setJobNo] = useState('')
  const [qty, setQty] = useState(1)
  const [scanText, setScanText] = useState('')
  const [queue, setQueue] = useState([])
  const [notice, setNotice] = useState(null)
  const [busy, setBusy] = useState(false)

  const scanRef = useRef(null)
  const opRef = useRef(null)

  const focusScan = () => setTimeout(() => { scanRef.current?.focus(); scanRef.current?.select?.() }, 0)

  const loadRef = useCallback(async () => {
    try {
      const [e, j, g, t] = await Promise.all([api('/employees'), api('/jobs'), api('/gauges'), api('/cutting-tools')])
      setEmployees(e.items)
      setJobs(j.items)
      setGauges(g.items)
      setTools(t.items)
      setLoadError('')
    } catch (err) {
      setLoadError(err.message)
    }
  }, [])

  useEffect(() => { loadRef() }, [loadRef])

  // ---- Operator resolution (badge or name) --------------------------------
  const findEmployee = useCallback(
    (text) => {
      const v = String(text || '').trim().toLowerCase()
      if (!v) return null
      return employees.find((e) => e.badge.toLowerCase() === v) || employees.find((e) => e.name.toLowerCase() === v) || null
    },
    [employees],
  )

  const handleOperatorChange = (value) => {
    setOperatorText(value)
    setOperatorError('')
    const emp = findEmployee(value)
    setOperator(emp)
    if (!emp && value.trim()) setOperatorError('')
  }

  const commitOperator = () => {
    const value = operatorText.trim()
    if (!value) {
      setOperator(null)
      setOperatorError('')
      return null
    }
    const emp = findEmployee(value)
    if (!emp) {
      setOperator(null)
      setOperatorError(`No operator matches "${value}". Scan a badge like B-0101 or type a name (Ravi, Meena, Karthik).`)
      return null
    }
    setOperator(emp)
    setOperatorError('')
    setOperatorText(emp.badge)
    if (emp.active) focusScan()
    return emp
  }

  const switchMode = (next) => {
    if (next === mode) return
    setMode(next)
    setQueue([])
    setScanText('')
    setNotice(null)
    if (operator?.active) focusScan()
    else setTimeout(() => opRef.current?.focus(), 0)
  }

  // ---- Return queue --------------------------------------------------------
  const enqueueCode = (rawCode) => {
    const code = String(rawCode || '').trim().toUpperCase()
    if (!code) return
    const g = gauges.find((x) => x.gauge_id.toUpperCase() === code)
    if (g) {
      if (g.status !== 'ISSUED') {
        setNotice({ type: 'error', text: `Gauge ${g.gauge_id} is not currently issued (status: ${g.status.toLowerCase()}) — nothing to return.` })
        return
      }
      if (queue.some((q) => q.code === g.gauge_id)) {
        setNotice({ type: 'error', text: `${g.gauge_id} is already in the return list.` })
        return
      }
      setQueue((q) => [
        ...q,
        {
          ...EMPTY_LINE, kind: 'GAUGE', code: g.gauge_id, description: g.description, serial: g.serial_number,
          heldBy: g.issued_to ? `${g.issued_to.name} (${g.issued_to.badge})` : '',
        },
      ])
      setNotice(null)
      return
    }
    const t = tools.find((x) => x.tool_id.toUpperCase() === code)
    if (t) {
      if (!operator) {
        setNotice({ type: 'error', text: 'Scan or enter the operator returning the item first.' })
        return
      }
      if (queue.some((q) => q.code === t.tool_id)) {
        setNotice({ type: 'error', text: `${t.tool_id} is already in the return list — adjust its quantities there.` })
        return
      }
      const out = (t.outstanding || []).find((o) => o.employee_id === operator.id)
      if (!out || out.qty <= 0) {
        setNotice({ type: 'error', text: `${operator.name} (${operator.badge}) has no outstanding ${t.tool_id} (${t.description}) to return.` })
        return
      }
      setQueue((q) => [
        ...q,
        { ...EMPTY_LINE, kind: 'TOOL', code: t.tool_id, description: t.description, maximum: out.qty, max: out.qty, good: out.qty },
      ])
      setNotice(null)
      return
    }
    setNotice({ type: 'error', text: `Unknown item code "${rawCode}". Use a gauge ID (G-xxx) or cutting tool ID (T-xxx).` })
  }

  const updateLine = (code, patch) => setQueue((q) => q.map((line) => (line.code === code ? { ...line, ...patch } : line)))
  const removeLine = (code) => setQueue((q) => q.filter((line) => line.code !== code))

  // ---- Scanner submit ------------------------------------------------------
  const handleScan = async (e) => {
    e?.preventDefault()
    const code = scanText.trim()
    if (busy) return
    if (!code) return
    if (!operator) {
      setNotice({ type: 'error', text: 'Scan or enter the operator badge first (e.g. B-0101 or "Ravi").' })
      opRef.current?.focus()
      return
    }
    if (mode === 'return') {
      enqueueCode(code)
      setScanText('')
      focusScan()
      return
    }
    // ---- ISSUE ----
    if (!operator.active) {
      setNotice({ type: 'error', text: `${operator.name} (${operator.badge}) is inactive${operator.exit_date ? ` (left ${operator.exit_date})` : ''}. New issues are blocked — choose an active operator.` })
      setScanText('')
      return
    }
    if (!jobNo) {
      setNotice({ type: 'error', text: 'Select an active production job before issuing.' })
      setScanText('')
      return
    }
    setBusy(true)
    try {
      const res = await api('/issue', {
        method: 'POST',
        body: { code, employee: operator.badge, job_no: jobNo, qty: mode === 'issue' ? Number(qty) || 1 : 1 },
      })
      setNotice({ type: 'success', text: res.message })
      setScanText('')
      await loadRef()
    } catch (err) {
      setNotice({ type: 'error', text: err.message })
      setScanText('')
    } finally {
      setBusy(false)
      focusScan()
    }
  }

  // ---- Confirm batch return ------------------------------------------------
  const submitReturns = async () => {
    if (!operator) {
      setNotice({ type: 'error', text: 'Scan or enter the operator badge first.' })
      return
    }
    if (queue.length === 0) {
      setNotice({ type: 'error', text: 'The return list is empty — scan an issued item first.' })
      return
    }
    for (const line of queue) {
      if (line.kind === 'TOOL') {
        const total = Number(line.good) + Number(line.worn) + Number(line.consumed)
        if (!Number.isFinite(total) || total < 1) {
          setNotice({ type: 'error', text: `${line.code}: total returned quantity must be at least 1.` })
          return
        }
        if (total > line.max) {
          setNotice({ type: 'error', text: `${line.code}: total ${total} exceeds the ${line.max} unit(s) outstanding with ${operator.name}.` })
          return
        }
      }
    }
    setBusy(true)
    try {
      const items = queue.map((line) =>
        line.kind === 'GAUGE'
          ? { code: line.code, condition: line.condition }
          : { code: line.code, good: Number(line.good) || 0, worn: Number(line.worn) || 0, consumed: Number(line.consumed) || 0 },
      )
      const res = await api('/returns', {
        method: 'POST',
        body: { items, employee: operator.badge, job_no: jobNo || null },
      })
      setNotice({ type: 'success', text: [res.message, ...res.items.map((i) => i.message)].join(' ') })
      setQueue([])
      await loadRef()
    } catch (err) {
      setNotice({ type: 'error', text: err.message })
    } finally {
      setBusy(false)
      focusScan()
    }
  }

  // ---- Derived lists -------------------------------------------------------
  const activeJobs = useMemo(() => jobs.filter((j) => j.active), [jobs])
  const heldGauges = useMemo(
    () => (operator ? gauges.filter((g) => g.status === 'ISSUED' && g.issued_to?.employee_id === operator.id) : []),
    [gauges, operator],
  )
  const heldTools = useMemo(() => {
    if (!operator) return []
    const rows = []
    tools.forEach((t) => (t.outstanding || []).forEach((o) => { if (o.employee_id === operator.id && o.qty > 0) rows.push({ tool_id: t.tool_id, description: t.description, qty: o.qty }) }))
    return rows
  }, [tools, operator])
  const availableGauges = useMemo(() => gauges.filter((g) => g.status === 'AVAILABLE'), [gauges])
  const lowStockTools = useMemo(() => tools.filter((t) => t.low_stock), [tools])

  return (
    <div className="space-y-4">
      {/* Mode switch */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-slate-300 bg-white p-1 shadow-sm">
          {['issue', 'return'].map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => switchMode(m)}
              className={`rounded-md px-5 py-2 text-sm font-semibold ${mode === m ? (m === 'issue' ? 'bg-sky-600 text-white' : 'bg-emerald-600 text-white') : 'text-slate-600 hover:bg-slate-100'}`}
            >
              {m === 'issue' ? 'Issue' : 'Return'}
            </button>
          ))}
        </div>
        <p className="text-xs text-slate-500">
          Scanner-ready: scan operator badge, then scan each item code — <span className="font-semibold text-slate-700">Enter</span> submits.
        </p>
      </div>

      {loadError && <Alert type="error" title="Could not load reference data">{loadError}</Alert>}
      {notice && (
        <Alert type={notice.type} onClose={() => setNotice(null)}>
          {notice.text}
        </Alert>
      )}

      <div className="grid gap-5 xl:grid-cols-3">
        <div className="space-y-5 xl:col-span-2">
          {/* Step 1: operator */}
          <Card title="1 · Operator">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
              <div className="flex-1">
                <Field label="Scan badge or type name / badge" hint="Try B-0101, B-0102, B-0103 or Ravi / Meena / Karthik. Press Enter to confirm.">
                  <input
                    ref={opRef}
                    className={`${inputClass} text-base`}
                    list="operator-options"
                    value={operatorText}
                    onChange={(e) => handleOperatorChange(e.target.value)}
                    onBlur={commitOperator}
                    onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); commitOperator() } }}
                    placeholder="e.g. B-0101"
                    autoComplete="off"
                    spellCheck={false}
                    autoFocus
                  />
                  <datalist id="operator-options">
                    {employees.map((emp) => (
                      <option key={emp.badge} value={emp.badge}>{emp.name}{emp.active ? '' : ' (inactive)'}</option>
                    ))}
                    {employees.map((emp) => (
                      <option key={`n-${emp.badge}`} value={emp.name}>{emp.badge}</option>
                    ))}
                  </datalist>
                </Field>
                {operatorError && <p className="mt-1 text-sm font-medium text-rose-700">{operatorError}</p>}
              </div>
              <div className="sm:w-72">
                {operator ? (
                  <div className={`rounded-md border p-3 ${operator.active ? 'border-emerald-200 bg-emerald-50' : 'border-rose-300 bg-rose-50'}`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-base font-bold text-slate-900">{operator.name}</span>
                      <Pill tone={operator.active ? 'emerald' : 'rose'}>{operator.active ? 'Active' : 'Inactive'}</Pill>
                    </div>
                    <div className="mt-0.5 text-sm text-slate-600">Badge {operator.badge}</div>
                    {!operator.active && (
                      <div className="mt-1 text-xs font-medium text-rose-800">
                        Left {operator.exit_date || 'the company'} — new issues blocked{operatorText ? '' : ''}. Returns are still accepted.
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="rounded-md border border-dashed border-slate-300 p-3 text-sm text-slate-500">No operator selected yet.</div>
                )}
              </div>
            </div>
          </Card>

          {/* Step 2: job + qty */}
          <Card title="2 · Production job & quantity">
            <div className="grid gap-4 sm:grid-cols-3">
              <Field
                label={mode === 'issue' ? 'Active production job (required)' : 'Production job (optional)'}
                className="sm:col-span-2"
                hint={activeJobs.map((j) => `${j.job_no} → ${j.machine} / ${j.part_no}`).join('  ·  ')}
              >
                <select className={inputClass} value={jobNo} onChange={(e) => setJobNo(e.target.value)}>
                  <option value="">{mode === 'issue' ? 'Select active job…' : 'No job selected'}</option>
                  {activeJobs.map((j) => (
                    <option key={j.job_no} value={j.job_no}>{j.job_no} · {j.machine} · {j.part_no}</option>
                  ))}
                </select>
              </Field>
              {mode === 'issue' && (
                <Field label="Quantity (cutting tools)" hint="Gauges are always issued as 1.">
                  <input
                    type="number"
                    min="1"
                    step="1"
                    className={inputClass}
                    value={qty}
                    onChange={(e) => setQty(e.target.value === '' ? '' : Math.max(1, Math.floor(Number(e.target.value) || 1)))}
                  />
                </Field>
              )}
            </div>
          </Card>

          {/* Step 3: scanner */}
          <Card
            title={mode === 'issue' ? '3 · Scan item to issue' : '3 · Scan items to return'}
            subtitle={
              mode === 'issue'
                ? 'Each scan issues immediately — the server re-validates availability, reservation, expiry and operator status.'
                : 'Each scan adds the item to the return list below. Confirm the list once all items are scanned.'
            }
          >
            <form onSubmit={handleScan} className="flex flex-col gap-2 sm:flex-row">
              <input
                ref={scanRef}
                className={`${inputClass} flex-1 border-2 border-sky-400 py-3 font-mono text-lg font-semibold uppercase tracking-wide focus:border-sky-600`}
                value={scanText}
                onChange={(e) => setScanText(e.target.value)}
                placeholder={mode === 'issue' ? 'Scan or type item code (G-005 / T-102) then Enter' : 'Scan or type item code (G-004 / T-101) then Enter'}
                autoComplete="off"
                spellCheck={false}
                autoFocus
                disabled={busy}
              />
              <button type="submit" className={mode === 'issue' ? btnPrimary : `${btnPrimary} !bg-emerald-600 hover:!bg-emerald-700`} disabled={busy}>
                {busy ? 'Working…' : mode === 'issue' ? 'Issue item' : 'Add to return list'}
              </button>
            </form>
            <p className="mt-2 text-xs text-slate-500">
              Manual entry works the same way: type the code and press Enter. {mode === 'return' ? 'Gauge returns default to Available; change the condition in the list if needed.' : ''}
            </p>
          </Card>

          {/* Return list */}
          {mode === 'return' && (
            <Card
              title={`Return list (${queue.length} item${queue.length === 1 ? '' : 's'})`}
              subtitle={operator ? `Returning from ${operator.name} (${operator.badge})` : 'Select an operator above'}
              right={
                <button type="button" className={btnPrimary} disabled={busy || queue.length === 0} onClick={submitReturns}>
                  {busy ? 'Submitting…' : `Confirm return (${queue.length})`}
                </button>
              }
              bodyClassName="overflow-x-auto"
            >
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Item</th>
                    <th className="px-3 py-2">{`Condition / Good · Worn-Scrapped · Consumed`}</th>
                    <th className="px-3 py-2 text-right">Total</th>
                    <th className="px-3 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {queue.length === 0 && (
                    <tr><td colSpan={4} className="px-3 py-8 text-center text-sm text-slate-500">No items yet — scan an issued gauge or cutting tool.</td></tr>
                  )}
                  {queue.map((line) => {
                    const total = line.kind === 'TOOL' ? Number(line.good) + Number(line.worn) + Number(line.consumed) : 1
                    const over = line.kind === 'TOOL' && total > line.max
                    return (
                      <tr key={line.code} className="align-top">
                        <td className="px-3 py-3">
                          <div className="font-semibold text-slate-800">{line.code}</div>
                          <div className="text-xs text-slate-500">{line.description}{line.serial ? ` · ${line.serial}` : ''}</div>
                          <Pill tone={line.kind === 'GAUGE' ? 'sky' : 'amber'} className="mt-1">{line.kind === 'GAUGE' ? 'Gauge' : 'Cutting tool'}</Pill>
                        </td>
                        <td className="px-3 py-3">
                          {line.kind === 'GAUGE' ? (
                            <select
                              className={`${inputClass} max-w-xs`}
                              value={line.condition}
                              onChange={(e) => updateLine(line.code, { condition: e.target.value })}
                            >
                              <option value="AVAILABLE">Good — return to Available</option>
                              <option value="DAMAGED">Damaged — mark Damaged</option>
                              <option value="CALIBRATION">Send to Calibration</option>
                            </select>
                          ) : (
                            <div>
                              <div className="grid max-w-xs grid-cols-3 gap-2">
                                {[
                                  ['good', 'Good'],
                                  ['worn', 'Worn/Scrap'],
                                  ['consumed', 'Consumed'],
                                ].map(([key, label]) => (
                                  <label key={key} className="block">
                                    <span className="mb-0.5 block text-[11px] font-semibold uppercase text-slate-500">{label}</span>
                                    <input
                                      type="number"
                                      min="0"
                                      step="1"
                                      className={`${inputClass} px-2 py-1.5 text-center`}
                                      value={line[key]}
                                      onChange={(e) => updateLine(line.code, { [key]: Math.max(0, Math.floor(Number(e.target.value) || 0)) })}
                                    />
                                  </label>
                                ))}
                              </div>
                              <div className="mt-1 text-xs text-slate-500">Outstanding with operator: {line.max} (only Good units return to stock)</div>
                            </div>
                          )}
                        </td>
                        <td className={`px-3 py-3 text-right font-bold tabular-nums ${over ? 'text-rose-700' : 'text-slate-800'}`}>
                          {total}
                          {line.kind === 'TOOL' && <span className="font-normal text-slate-500"> / {line.max}</span>}
                        </td>
                        <td className="px-3 py-3 text-right">
                          <button type="button" className={btnSmall} onClick={() => removeLine(line.code)}>Remove</button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </Card>
          )}
        </div>

        {/* Side panel */}
        <div className="space-y-5">
          <Card title={mode === 'return' ? 'Held by this operator' : 'Ready to issue'}>
            {mode === 'return' ? (
              !operator ? (
                <p className="text-sm text-slate-500">Select an operator to see the items currently held.</p>
              ) : heldGauges.length === 0 && heldTools.length === 0 ? (
                <p className="text-sm text-slate-500">{operator.name} has no outstanding gauges or tools.</p>
              ) : (
                <ul className="space-y-2">
                  {heldGauges.map((g) => (
                    <li key={g.gauge_id} className="flex items-start justify-between gap-2 rounded-md border border-slate-200 p-2.5">
                      <div className="min-w-0">
                        <div className="text-sm font-semibold text-slate-800">{g.gauge_id} <span className="font-normal text-slate-500">· {g.description}</span></div>
                        <div className="text-xs text-slate-500">{g.issued_to?.job_no ? `Job ${g.issued_to.job_no}` : 'No job recorded'}</div>
                        {!g.issued_to?.employee_active && null}
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1">
                        <Pill tone="sky">Gauge</Pill>
                        <button type="button" className={btnSmall} onClick={() => enqueueCode(g.gauge_id)}>Add</button>
                      </div>
                    </li>
                  ))}
                  {heldTools.map((t) => (
                    <li key={t.tool_id} className="flex items-start justify-between gap-2 rounded-md border border-slate-200 p-2.5">
                      <div className="min-w-0">
                        <div className="text-sm font-semibold text-slate-800">{t.tool_id} <span className="font-normal text-slate-500">· {t.description}</span></div>
                        <div className="text-xs text-slate-500">{t.qty} unit(s) outstanding</div>
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1">
                        <Pill tone="amber">{t.qty} out</Pill>
                        <button type="button" className={btnSmall} onClick={() => enqueueCode(t.tool_id)}>Add</button>
                      </div>
                    </li>
                  ))}
                </ul>
              )
            ) : (
              <div className="space-y-4">
                <div>
                  <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Available gauges ({availableGauges.length})</div>
                  {availableGauges.length === 0 && <p className="text-sm text-slate-500">No gauges are currently available.</p>}
                  <ul className="space-y-1.5">
                    {availableGauges.map((g) => (
                      <li key={g.gauge_id} className="flex items-center justify-between gap-2 rounded-md border border-slate-200 px-2.5 py-2 text-sm">
                        <div className="min-w-0">
                          <span className="font-semibold text-slate-800">{g.gauge_id}</span>{' '}
                          <span className="text-slate-600">{g.description}</span>
                          <div className="text-xs text-slate-500">Expires {g.calibration_expiry}</div>
                        </div>
                        <CalBadge state={g.calibration_state} days={g.days_to_expiry} />
                      </li>
                    ))}
                  </ul>
                </div>
                <div>
                  <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Low-stock tools ({lowStockTools.length})</div>
                  {lowStockTools.length === 0 ? (
                    <p className="text-sm text-slate-500">No low-stock alerts.</p>
                  ) : (
                    <ul className="space-y-1.5">
                      {lowStockTools.map((t) => (
                        <li key={t.tool_id} className="flex items-center justify-between rounded-md border border-rose-200 bg-rose-50 px-2.5 py-2 text-sm">
                          <span className="font-semibold text-slate-800">{t.tool_id} <span className="font-normal text-slate-600">{t.description}</span></span>
                          <Pill tone="rose">{t.stock} / min {t.min_stock}</Pill>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <div className="text-xs text-slate-500">
                  Only <span className="font-semibold text-slate-700">Available</span> gauges are listed. Reserved gauges can only be issued to the operator they are reserved for.
                </div>
              </div>
            )}
          </Card>

          <Card title="Status legend">
            <div className="flex flex-wrap gap-1.5">
              <StatusPill status="AVAILABLE" />
              <StatusPill status="ISSUED" />
              <StatusPill status="RESERVED" />
              <StatusPill status="CALIBRATION" />
              <StatusPill status="DAMAGED" />
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
