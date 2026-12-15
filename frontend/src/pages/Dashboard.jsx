import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { Alert, CalBadge, Card, EmptyRow, Pill, StatusPill, btnSecondary, fmtDateTime } from '../components/ui'

function StatCard({ label, value, sub, tone = 'slate', onClick }) {
  const tones = {
    slate: 'border-slate-200',
    emerald: 'border-emerald-200',
    sky: 'border-sky-200',
    violet: 'border-violet-200',
    amber: 'border-amber-300 bg-amber-50/40',
    rose: 'border-rose-300 bg-rose-50/40',
  }
  const valueTones = {
    slate: 'text-slate-900',
    emerald: 'text-emerald-700',
    sky: 'text-sky-700',
    violet: 'text-violet-700',
    amber: 'text-amber-700',
    rose: 'text-rose-700',
  }
  const Comp = onClick ? 'button' : 'div'
  return (
    <Comp
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`rounded-lg border bg-white p-4 text-left shadow-sm ${tones[tone]} ${onClick ? 'transition-colors hover:bg-slate-50' : ''}`}
    >
      <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-3xl font-bold tabular-nums ${valueTones[tone]}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-slate-500">{sub}</div>}
    </Comp>
  )
}

export default function Dashboard({ onNavigate }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      setData(await api('/dashboard'))
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    load()
    const timer = setInterval(load, 30000)
    return () => clearInterval(timer)
  }, [load])

  if (error) return <Alert type="error" title="Could not load dashboard">{error}</Alert>
  if (!data) return <div className="py-16 text-center text-sm text-slate-500">Loading dashboard…</div>

  const c = data.counts
  const ts = data.tools_summary
  const calibrationAttention = [...data.expired_gauges, ...data.due_soon_gauges]

  return (
    <div className="space-y-5">
      {/* ---- Stat cards ---- */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
        <StatCard label="Total gauges" value={c.total} sub={`${c.calibration} in calibration · ${c.damaged} damaged`} />
        <StatCard label="Available gauges" value={c.available} tone="emerald" sub="Ready to issue" onClick={() => onNavigate('gauges')} />
        <StatCard label="Issued gauges" value={c.issued} tone="sky" sub="Currently with operators" onClick={() => onNavigate('gauges')} />
        <StatCard label="Reserved" value={c.reserved} tone="violet" sub={`${data.upcoming_reservations.length} upcoming reservation(s)`} onClick={() => onNavigate('reservations')} />
        <StatCard label="Calibration due soon" value={c.due_soon} tone="amber" sub="Expiring within 7 days" />
        <StatCard label="Expired gauges" value={c.expired} tone={c.expired ? 'rose' : 'slate'} sub="Issuance blocked" />
        <StatCard
          label="Cutting tool stock"
          value={ts.total_units_in_stock}
          sub={`${ts.total_tools} tools · ${ts.total_units_issued} unit(s) issued out`}
          onClick={() => onNavigate('tools')}
        />
        <StatCard
          label="Low-stock alerts"
          value={ts.low_stock_count}
          tone={ts.low_stock_count ? 'rose' : 'emerald'}
          sub="At or below minimum stock"
          onClick={() => onNavigate('tools')}
        />
      </div>

      {/* ---- Investigation flags (seeded anomalies, never auto-corrected) ---- */}
      {data.flags.length > 0 && (
        <Alert type="error" title={`Investigation flags (${data.flags.length}) — historical records preserved, not auto-corrected`}>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            {data.flags.map((f, i) => (
              <li key={i}><span className="font-semibold">{f.item}:</span> {f.message}</li>
            ))}
          </ul>
        </Alert>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        {/* ---- Calibration attention ---- */}
        <Card title="Calibration attention" subtitle="Expired and due within 7 days (IST)" bodyClassName="overflow-x-auto">
          <table className="w-full min-w-[560px] text-left text-sm">
            <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2">Gauge</th>
                <th className="px-3 py-2">Expiry</th>
                <th className="px-3 py-2">Calibration</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Held by</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {calibrationAttention.length === 0 && <EmptyRow colSpan={5}>No calibration warnings.</EmptyRow>}
              {calibrationAttention.map((g) => (
                <tr key={g.gauge_id} className={g.calibration_state === 'EXPIRED' ? 'bg-rose-50/50' : 'bg-amber-50/40'}>
                  <td className="px-3 py-2">
                    <div className="font-semibold text-slate-800">{g.gauge_id}</div>
                    <div className="text-xs text-slate-500">{g.description} · {g.serial_number}</div>
                  </td>
                  <td className="px-3 py-2 tabular-nums text-slate-700">{g.calibration_expiry || '—'}</td>
                  <td className="px-3 py-2"><CalBadge state={g.calibration_state} days={g.days_to_expiry} /></td>
                  <td className="px-3 py-2"><StatusPill status={g.status} /></td>
                  <td className="px-3 py-2 text-xs text-slate-600">
                    {g.issued_to ? `${g.issued_to.name} (${g.issued_to.badge})` : g.reservation ? `Reserved: ${g.reservation.name}` : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        {/* ---- Low stock ---- */}
        <Card title="Low-stock alerts" subtitle="Tools at or below minimum stock" bodyClassName="overflow-x-auto">
          <table className="w-full min-w-[480px] text-left text-sm">
            <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2">Tool</th>
                <th className="px-3 py-2 text-right">In stock</th>
                <th className="px-3 py-2 text-right">Minimum</th>
                <th className="px-3 py-2">Alert</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.low_stock.length === 0 && <EmptyRow colSpan={4}>All cutting tools are above minimum stock.</EmptyRow>}
              {data.low_stock.map((t) => (
                <tr key={t.tool_id} className="bg-rose-50/50">
                  <td className="px-3 py-2">
                    <div className="font-semibold text-slate-800">{t.tool_id}</div>
                    <div className="text-xs text-slate-500">{t.description}</div>
                  </td>
                  <td className="px-3 py-2 text-right font-bold tabular-nums text-rose-700">{t.stock}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-slate-600">{t.min_stock}</td>
                  <td className="px-3 py-2"><Pill tone="rose">Reorder</Pill></td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {data.tools.map((t) => (
              <div key={t.tool_id} className={`rounded-md border px-2.5 py-2 text-xs ${t.low_stock ? 'border-rose-200 bg-rose-50' : 'border-slate-200 bg-slate-50'}`}>
                <div className="font-semibold text-slate-700">{t.tool_id}</div>
                <div className="truncate text-slate-500">{t.description}</div>
                <div className="mt-1 font-bold tabular-nums text-slate-800">{t.stock} <span className="font-normal text-slate-500">/ min {t.min_stock}</span></div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* ---- Currently issued: gauges ---- */}
      <Card
        title="Currently issued gauges"
        subtitle={`${data.issued_gauges.length} gauge(s) with operators`}
        right={<button type="button" className={btnSecondary} onClick={() => onNavigate('workbench')}>Open Issue / Return</button>}
        bodyClassName="overflow-x-auto"
      >
        <table className="w-full min-w-[820px] text-left text-sm">
          <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-3 py-2">Gauge</th>
              <th className="px-3 py-2">Issued to</th>
              <th className="px-3 py-2">Job</th>
              <th className="px-3 py-2">Issued at</th>
              <th className="px-3 py-2">Calibration expiry</th>
              <th className="px-3 py-2">Flags</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.issued_gauges.length === 0 && <EmptyRow colSpan={6}>No gauges are currently issued.</EmptyRow>}
            {data.issued_gauges.map((g) => (
              <tr key={g.gauge_id}>
                <td className="px-3 py-2">
                  <div className="font-semibold text-slate-800">{g.gauge_id}</div>
                  <div className="text-xs text-slate-500">{g.description} · {g.serial_number}</div>
                </td>
                <td className="px-3 py-2">
                  <span className="font-medium text-slate-800">{g.issued_to?.name || '—'}</span>{' '}
                  <span className="text-xs text-slate-500">{g.issued_to?.badge}</span>
                  {g.issued_to && !g.issued_to.employee_active && <Pill tone="rose" className="ml-1">Inactive</Pill>}
                </td>
                <td className="px-3 py-2 text-slate-700">{g.issued_to?.job_no || '—'}</td>
                <td className="px-3 py-2 text-xs text-slate-600">{fmtDateTime(g.issued_to?.issued_at)}</td>
                <td className="px-3 py-2">
                  <div className="tabular-nums text-slate-700">{g.calibration_expiry || '—'}</div>
                  <CalBadge state={g.calibration_state} days={g.days_to_expiry} />
                </td>
                <td className="px-3 py-2">
                  {g.flags.length === 0 ? <span className="text-xs text-slate-400">None</span> : g.flags.map((f) => (
                    <div key={f.code} className={`text-xs font-medium ${f.severity === 'critical' ? 'text-rose-700' : 'text-amber-700'}`}>{f.message}</div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        {/* ---- Currently issued: tools ---- */}
        <Card title="Cutting tools issued out" subtitle="Outstanding quantities per operator" bodyClassName="overflow-x-auto">
          <table className="w-full min-w-[560px] text-left text-sm">
            <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2">Tool</th>
                <th className="px-3 py-2">Operator</th>
                <th className="px-3 py-2 text-right">Outstanding</th>
                <th className="px-3 py-2">Job</th>
                <th className="px-3 py-2">Last issued</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.issued_tools.length === 0 && <EmptyRow colSpan={5}>No cutting tools are currently issued out.</EmptyRow>}
              {data.issued_tools.map((t, i) => (
                <tr key={`${t.tool_id}-${t.badge}-${i}`}>
                  <td className="px-3 py-2">
                    <div className="font-semibold text-slate-800">{t.tool_id}</div>
                    <div className="text-xs text-slate-500">{t.description}</div>
                  </td>
                  <td className="px-3 py-2">
                    {t.name} <span className="text-xs text-slate-500">{t.badge}</span>
                    {!t.employee_active && <Pill tone="rose" className="ml-1">Inactive</Pill>}
                  </td>
                  <td className="px-3 py-2 text-right font-bold tabular-nums text-slate-800">{t.qty}</td>
                  <td className="px-3 py-2 text-slate-700">{t.job_no || '—'}</td>
                  <td className="px-3 py-2 text-xs text-slate-600">{fmtDateTime(t.last_issued_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>

        {/* ---- Upcoming reservations ---- */}
        <Card
          title="Upcoming reservations"
          subtitle="Active holds on gauges"
          right={<button type="button" className={btnSecondary} onClick={() => onNavigate('reservations')}>Manage</button>}
          bodyClassName="overflow-x-auto"
        >
          <table className="w-full min-w-[560px] text-left text-sm">
            <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2">Gauge</th>
                <th className="px-3 py-2">Reserved for</th>
                <th className="px-3 py-2">Job</th>
                <th className="px-3 py-2">Reserved date</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.upcoming_reservations.length === 0 && <EmptyRow colSpan={4}>No upcoming reservations.</EmptyRow>}
              {data.upcoming_reservations.map((r) => (
                <tr key={r.id}>
                  <td className="px-3 py-2">
                    <div className="font-semibold text-slate-800">{r.gauge_id}</div>
                    <div className="text-xs text-slate-500">{r.description}</div>
                  </td>
                  <td className="px-3 py-2">{r.name} <span className="text-xs text-slate-500">{r.badge}</span></td>
                  <td className="px-3 py-2 text-slate-700">{r.job_no || '—'}</td>
                  <td className="px-3 py-2 tabular-nums font-medium text-slate-800">{r.reserved_for_date}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </div>
  )
}
