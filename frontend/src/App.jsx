import { useEffect, useState } from 'react'
import { api, clearAuth, getStoredUser, getToken, setStoredUser } from './api'
import Dashboard from './pages/Dashboard'
import Workbench from './pages/Workbench'
import Gauges from './pages/Gauges'
import Tools from './pages/Tools'
import Reservations from './pages/Reservations'
import Audit from './pages/Audit'
import Team from './pages/Team'
import Login from './pages/Login'
import { Pill } from './components/ui'

const NAV = [
  { key: 'dashboard', label: 'Dashboard', icon: 'M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z' },
  { key: 'workbench', label: 'Issue / Return', icon: 'M4 7V4h3M20 7V4h-3M4 17v3h3M20 17v3h-3M7 12h10' },
  { key: 'gauges', label: 'Gauges', icon: 'M12 21a9 9 0 1 1 9-9M12 12l4-4M12 21v-3M3 12h3' },
  { key: 'tools', label: 'Cutting Tools', icon: 'M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.3 2.3-2-2z' },
  { key: 'reservations', label: 'Reservations', icon: 'M8 2v4M16 2v4M3 9h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z' },
  { key: 'audit', label: 'Audit Trail', icon: 'M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2' },
  { key: 'team', label: 'Employees & Jobs', icon: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8' },
]

const TITLES = {
  dashboard: { title: 'Dashboard', subtitle: 'Tool-room status at a glance' },
  workbench: { title: 'Issue / Return', subtitle: 'Scan operator badge, pick job, scan item' },
  gauges: { title: 'Gauge Management', subtitle: 'Serialized gauges and calibration control' },
  tools: { title: 'Cutting Tools', subtitle: 'Consumable stock levels and outstanding quantities' },
  reservations: { title: 'Reservations', subtitle: 'Reserve gauges for upcoming jobs' },
  audit: { title: 'Audit Trail', subtitle: 'Every issue, return, reservation, undo and correction' },
  team: { title: 'Employees & Jobs', subtitle: 'Operators on record and active production jobs' },
}

function Icon({ d }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="h-[18px] w-[18px] shrink-0">
      <path d={d} />
    </svg>
  )
}

function Brand({ compact = false }) {
  return (
    <div className={`flex items-center gap-3 ${compact ? '' : 'px-4 py-4 lg:px-5 lg:py-5'}`}>
      <div className="flex h-9 w-9 items-center justify-center rounded-md bg-sky-600 text-sm font-bold text-white">TR</div>
      <div className="leading-tight">
        <div className="text-sm font-bold tracking-wide text-white">TOOL ROOM</div>
        <div className="text-[11px] uppercase tracking-widest text-slate-400">Gauge &amp; Tool Manager</div>
      </div>
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState(() => (getToken() ? getStoredUser() : null))
  const [checking, setChecking] = useState(() => !!getToken())
  const [page, setPage] = useState('dashboard')
  const [meta, setMeta] = useState(null)

  // Return to the login screen whenever any API call reports 401.
  useEffect(() => {
    const onUnauthorized = () => {
      setUser(null)
      setMeta(null)
    }
    window.addEventListener('toolroom:unauthorized', onUnauthorized)
    return () => window.removeEventListener('toolroom:unauthorized', onUnauthorized)
  }, [])

  // Validate a stored token against the server on page load.
  useEffect(() => {
    if (!getToken()) {
      setChecking(false)
      return
    }
    let cancelled = false
    api('/auth/me')
      .then((res) => {
        if (!cancelled) {
          setUser(res.user)
          setStoredUser(res.user)
        }
      })
      .catch(() => {
        if (!cancelled) setUser(null)
      })
      .finally(() => {
        if (!cancelled) setChecking(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!user) return
    api('/meta').then(setMeta).catch(() => {})
  }, [user])

  const handleLogin = (loggedInUser) => {
    setUser(loggedInUser)
    setPage('dashboard')
  }

  const handleLogout = async () => {
    try {
      await api('/auth/logout', { method: 'POST' })
    } catch {
      /* session may already be gone; clear locally regardless */
    }
    clearAuth()
    setUser(null)
    setMeta(null)
  }

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-navy-900">
        <div className="text-center">
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-md bg-sky-600 text-base font-bold text-white">TR</div>
          <p className="mt-3 text-sm text-slate-300">Checking your session…</p>
        </div>
      </div>
    )
  }

  if (!user) return <Login onLogin={handleLogin} />

  const heading = TITLES[page] || TITLES.dashboard
  const canManage = !!user.can_manage

  return (
    <div className="min-h-screen lg:flex">
      <aside className="flex flex-col bg-navy-900 text-slate-300 lg:fixed lg:inset-y-0 lg:left-0 lg:w-60">
        <div className="border-b border-white/10">
          <Brand />
        </div>
        <nav className="flex gap-1 overflow-x-auto px-2 py-3 lg:flex-col lg:overflow-visible lg:px-3">
          {NAV.map((item) => {
            const active = page === item.key
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setPage(item.key)}
                className={`flex shrink-0 items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm font-medium transition-colors lg:w-full ${
                  active ? 'bg-sky-600/25 text-white ring-1 ring-inset ring-sky-400/40' : 'text-slate-300 hover:bg-white/5 hover:text-white'
                }`}
              >
                <Icon d={item.icon} />
                <span className="whitespace-nowrap">{item.label}</span>
              </button>
            )
          })}
        </nav>
        <div className="mt-auto hidden border-t border-white/10 px-5 py-4 text-[11px] leading-relaxed text-slate-400 lg:block">
          <div className="flex items-center justify-between">
            <span>Signed in as</span>
            <Pill tone={canManage ? 'sky' : 'slate'}>{canManage ? 'Supervisor' : 'Clerk'}</Pill>
          </div>
          <div className="mt-1 text-xs font-semibold text-slate-200">{user.name}</div>
          <div className="mt-2">LAN mode · IST (UTC+05:30)</div>
        </div>
      </aside>

      <div className="min-w-0 flex-1 lg:pl-60">
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-[1500px] flex-wrap items-center justify-between gap-2 px-4 py-3 sm:px-6">
            <div>
              <h1 className="text-lg font-bold text-slate-900 sm:text-xl">{heading.title}</h1>
              <p className="text-xs text-slate-500">{heading.subtitle}</p>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {meta && (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 font-semibold text-amber-800 ring-1 ring-inset ring-amber-600/20">
                  Business date: {meta.business_date} IST{meta.business_date_mode === 'reference' ? ' (reference)' : ''}
                </span>
              )}
              <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 font-semibold text-slate-700 ring-1 ring-inset ring-slate-500/20">
                {user.name}
                <span className="rounded bg-sky-600/10 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-sky-700">
                  {canManage ? 'Supervisor' : 'Clerk'}
                </span>
              </span>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center rounded-md border border-slate-300 bg-white px-2.5 py-1 font-semibold text-slate-700 shadow-sm hover:bg-slate-50"
              >
                Sign out
              </button>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1500px] p-4 sm:p-6">
          {page === 'dashboard' && <Dashboard onNavigate={setPage} />}
          {page === 'workbench' && <Workbench />}
          {page === 'gauges' && <Gauges canManage={canManage} />}
          {page === 'tools' && <Tools canManage={canManage} />}
          {page === 'reservations' && <Reservations canManage={canManage} />}
          {page === 'audit' && <Audit canManage={canManage} />}
          {page === 'team' && <Team />}
        </main>
      </div>
    </div>
  )
}
