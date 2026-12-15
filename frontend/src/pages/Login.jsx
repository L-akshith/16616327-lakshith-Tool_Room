import { useRef, useState } from 'react'
import { api, setToken, setStoredUser } from '../api'
import { Alert, Field, btnPrimary, inputClass } from '../components/ui'

const DEMO_ACCOUNTS = [
  { username: 'clerk', password: 'clerk@123', label: 'Tool Room Clerk', detail: 'Issue, return, reserve, view' },
  { username: 'supervisor', password: 'super@123', label: 'Supervisor', detail: 'Everything + undo, corrections, cancel reservations' },
]

export default function Login({ onLogin }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const passwordRef = useRef(null)

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (!username.trim() || !password) {
      setError('Enter your username and password.')
      return
    }
    setBusy(true)
    try {
      const res = await api('/auth/login', { method: 'POST', body: { username: username.trim(), password } })
      setToken(res.token)
      setStoredUser(res.user)
      onLogin(res.user)
    } catch (err) {
      setError(err.message)
      setPassword('')
      passwordRef.current?.focus()
    } finally {
      setBusy(false)
    }
  }

  const fillDemo = (account) => {
    setUsername(account.username)
    setPassword(account.password)
    setError('')
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-navy-900 p-4">
      <div className="w-full max-w-md">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-md bg-sky-600 text-base font-bold tracking-wide text-white">
            TR
          </div>
          <div className="leading-tight">
            <div className="text-base font-bold tracking-wide text-white">TOOL ROOM</div>
            <div className="text-[11px] uppercase tracking-widest text-slate-400">Gauge &amp; Tool Manager</div>
          </div>
        </div>

        <div className="rounded-lg border border-white/10 bg-white p-6 shadow-xl sm:p-8">
          <h1 className="text-xl font-bold text-slate-900">Sign in</h1>
          <p className="mt-1 text-sm text-slate-500">
            Tool Room Gauge &amp; Cutting-Tool Manager — authorised personnel only.
          </p>

          {error && (
            <Alert type="error" className="mt-4" onClose={() => setError('')}>
              {error}
            </Alert>
          )}

          <form onSubmit={submit} className="mt-5 space-y-4" autoComplete="on">
            <Field label="Username">
              <input
                className={`${inputClass} py-2.5 text-base`}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); passwordRef.current?.focus() } }}
                placeholder="e.g. clerk"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                autoFocus
              />
            </Field>
            <Field label="Password">
              <input
                ref={passwordRef}
                type="password"
                className={`${inputClass} py-2.5 text-base`}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                autoComplete="current-password"
              />
            </Field>
            <button type="submit" className={`${btnPrimary} w-full py-2.5 text-base`} disabled={busy}>
              {busy ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          <div className="mt-6 border-t border-slate-200 pt-4">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Demo accounts (seeded)</div>
            <div className="mt-2 space-y-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.username}
                  type="button"
                  onClick={() => fillDemo(acc)}
                  className="flex w-full items-start justify-between gap-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-left hover:border-sky-300 hover:bg-sky-50"
                >
                  <span>
                    <span className="block text-sm font-semibold text-slate-800">{acc.label}</span>
                    <span className="block text-xs text-slate-500">{acc.detail}</span>
                  </span>
                  <span className="shrink-0 font-mono text-[11px] leading-5 text-slate-600">
                    {acc.username}
                    <br />
                    {acc.password}
                  </span>
                </button>
              ))}
            </div>
            <p className="mt-2 text-[11px] text-slate-500">Click an account to fill the form. Credentials can be changed before first start (see README).</p>
          </div>
        </div>

        <p className="mt-4 text-center text-xs text-slate-400">
          LAN-only · Sessions expire after 12 hours · All actions are recorded in the audit trail
        </p>
      </div>
    </div>
  )
}
