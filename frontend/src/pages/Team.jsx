import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { Alert, Card, EmptyRow, Pill } from '../components/ui'

export default function Team() {
  const [employees, setEmployees] = useState([])
  const [jobs, setJobs] = useState([])
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const [e, j] = await Promise.all([api('/employees'), api('/jobs')])
      setEmployees(e.items)
      setJobs(j.items)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => { load() }, [load])

  return (
    <div className="space-y-5">
      {error && <Alert type="error" title="Could not load employees and jobs">{error}</Alert>}
      <Alert type="info" title="Employee rules">
        Inactive operators can never receive new issues or new reservations. They can still return items they already hold (returns are accepted and audited).
        Karthik (B-0103) left on 2026-10-10; his existing gauge issue is preserved and flagged on the Dashboard for investigation.
      </Alert>

      <Card title={`Employees (${employees.length})`} subtitle="Badge is scanned or typed at the Issue / Return screen" bodyClassName="overflow-x-auto">
        <table className="w-full min-w-[820px] text-left text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-3 py-2.5">Badge</th>
              <th className="px-3 py-2.5">Name</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5">Exit date</th>
              <th className="px-3 py-2.5">Gauges held</th>
              <th className="px-3 py-2.5">Cutting tools outstanding</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {employees.length === 0 && <EmptyRow colSpan={6}>No employees on record.</EmptyRow>}
            {employees.map((emp) => (
              <tr key={emp.badge} className={emp.active ? '' : 'bg-rose-50/40'}>
                <td className="px-3 py-3 font-mono text-sm font-semibold text-slate-800">{emp.badge}</td>
                <td className="px-3 py-3 font-semibold text-slate-800">{emp.name}</td>
                <td className="px-3 py-3">{emp.active ? <Pill tone="emerald">Active</Pill> : <Pill tone="rose">Inactive</Pill>}</td>
                <td className="px-3 py-3 tabular-nums text-slate-700">{emp.exit_date || '—'}</td>
                <td className="px-3 py-3 text-slate-700">
                  {emp.issued_gauges.length === 0 ? <span className="text-slate-400">None</span> : emp.issued_gauges.map((g) => <Pill key={g} tone="sky" className="mr-1">{g}</Pill>)}
                </td>
                <td className="px-3 py-3 text-slate-700">
                  {emp.issued_tools.length === 0 ? (
                    <span className="text-slate-400">None</span>
                  ) : (
                    emp.issued_tools.map((t) => <Pill key={t.tool_id} tone="amber" className="mr-1">{t.qty} × {t.tool_id}</Pill>)
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card title={`Production jobs (${jobs.length})`} subtitle="Select an active job when issuing items" bodyClassName="overflow-x-auto">
        <table className="w-full min-w-[520px] text-left text-sm">
          <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-3 py-2.5">Job no.</th>
              <th className="px-3 py-2.5">Machine</th>
              <th className="px-3 py-2.5">Part no.</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {jobs.length === 0 && <EmptyRow colSpan={4}>No jobs on record.</EmptyRow>}
            {jobs.map((j) => (
              <tr key={j.job_no}>
                <td className="px-3 py-3 font-semibold text-slate-800">{j.job_no}</td>
                <td className="px-3 py-3 font-mono text-slate-700">{j.machine}</td>
                <td className="px-3 py-3 font-mono text-slate-700">{j.part_no}</td>
                <td className="px-3 py-3">{j.active ? <Pill tone="emerald">Active</Pill> : <Pill tone="slate">Closed</Pill>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}
