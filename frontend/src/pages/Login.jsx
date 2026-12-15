import { useRef, useState } from 'react'
import { api } from '../api'
import { Alert, Field, btnPrimary, inputClass } from '../components/ui'

const EMPTY_SIGN_IN = { username: '', password: '' }
const EMPTY_REGISTER = { name: '', username: '', password: '', confirm: '' }

export default function Login({ onLogin }) {
  const [mode, setMode] = useState('login') // 'login' | 'register'
  const [signIn, setSignIn] = useState(EMPTY_SIGN_IN)
  const [register, setRegister] = useState(EMPTY_REGISTER)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const passwordRef = useRef(null)

  const switchMode = (next) => {
    setMode(next)
    setError('')
  }

  const submitSignIn = async (e) => {
    e.preventDefault()
    setError('')
    if (!signIn.username.trim() || !signIn.password) {
      setError('Enter your username and password.')
      return
    }
    setBusy(true)
    try {
      const res = await api('/auth/login', { method: 'POST', body: { username: signIn.username.trim(), password: signIn.password } })
      onLogin(res.user)
    } catch (err) {
      setError(err.message)
      setSignIn((s) => ({ ...s, password: '' }))
      setTimeout(() => passwordRef.current?.focus(), 0)
    } finally {
      setBusy(false)
    }
  }

  const submitRegister = async (e) => {
    e.preventDefault()
    setError('')
    if (!register.name.trim() || !register.username.trim() || !register.password) {
      setError('Full name, username and password are required.')
      return
    }
    if (register.password !== register.confirm) {
      setError('Passwords do not match. Re-enter the same password in both fields.')
      return
    }
    setBusy(true)
    try {
      const res = await api('/auth/register', {
        method: 'POST',
        body: { name: register.name.trim(), username: register.username.trim(), password: register.password },
      })
      onLogin(res.user)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const registering = mode === 'register'
  const setReg = (key) => (e) => setRegister((r) => ({ ...r, [key]: e.target.value }))
  const setIn = (key) => (e) => setSignIn((s) => ({ ...s, [key]: e.target.value }))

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
          <h1 className="text-xl font-bold text-slate-900">{registering ? 'Create account' : 'Sign in'}</h1>
          <p className="mt-1 text-sm text-slate-500">
            {registering
              ? 'New accounts are created with the Tool Room Clerk role. A supervisor can perform undo, corrections and reservation cancellations.'
              : 'Tool Room Gauge & Cutting-Tool Manager — authorised personnel only.'}
          </p>

          {error && (
            <Alert type="error" className="mt-4" onClose={() => setError('')}>
              {error}
            </Alert>
          )}

          {!registering ? (
            <form onSubmit={submitSignIn} className="mt-5 space-y-4" autoComplete="on">
              <Field label="Username">
                <input
                  className={`${inputClass} py-2.5 text-base`}
                  value={signIn.username}
                  onChange={setIn('username')}
                  onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); passwordRef.current?.focus() } }}
                  placeholder="Enter your username"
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
                  value={signIn.password}
                  onChange={setIn('password')}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                />
              </Field>
              <button type="submit" className={`${btnPrimary} w-full py-2.5 text-base`} disabled={busy}>
                {busy ? 'Signing in…' : 'Sign in'}
              </button>
            </form>
          ) : (
            <form onSubmit={submitRegister} className="mt-5 space-y-4" autoComplete="off">
              <Field label="Full name">
                <input
                  className={`${inputClass} py-2.5 text-base`}
                  value={register.name}
                  onChange={setReg('name')}
                  placeholder="e.g. Asha Verma"
                  autoComplete="name"
                  autoFocus
                />
              </Field>
              <Field label="Username" hint="3–30 characters: letters, numbers, dot, dash or underscore.">
                <input
                  className={`${inputClass} py-2.5 text-base`}
                  value={register.username}
                  onChange={setReg('username')}
                  placeholder="Choose a username"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                />
              </Field>
              <Field label="Password" hint="At least 8 characters, including a letter and a number.">
                <input
                  type="password"
                  className={`${inputClass} py-2.5 text-base`}
                  value={register.password}
                  onChange={setReg('password')}
                  placeholder="Create a password"
                  autoComplete="new-password"
                />
              </Field>
              <Field label="Confirm password">
                <input
                  type="password"
                  className={`${inputClass} py-2.5 text-base`}
                  value={register.confirm}
                  onChange={setReg('confirm')}
                  placeholder="Re-enter the password"
                  autoComplete="new-password"
                />
              </Field>
              <button type="submit" className={`${btnPrimary} w-full py-2.5 text-base`} disabled={busy}>
                {busy ? 'Creating account…' : 'Create account'}
              </button>
            </form>
          )}

          <div className="mt-6 border-t border-slate-200 pt-4 text-center text-sm text-slate-600">
            {registering ? (
              <>
                Already have an account?{' '}
                <button type="button" onClick={() => switchMode('login')} className="font-semibold text-sky-700 hover:text-sky-800 hover:underline">
                  Sign in
                </button>
              </>
            ) : (
              <>
                New user?{' '}
                <button type="button" onClick={() => switchMode('register')} className="font-semibold text-sky-700 hover:text-sky-800 hover:underline">
                  Register
                </button>
              </>
            )}
          </div>
        </div>

        <p className="mt-4 text-center text-xs text-slate-400">
          LAN-only · Sessions expire after 12 hours · All actions are recorded in the audit trail
        </p>
      </div>
    </div>
  )
}
