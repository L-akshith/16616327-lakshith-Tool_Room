// Tiny fetch wrapper with bearer-token authentication.
// The token comes from POST /api/auth/login and is sent as
// `Authorization: Bearer <token>` on every request. On a 401 the stored
// credentials are cleared and a `toolroom:unauthorized` event is emitted so
// the App can return to the login screen.
const TOKEN_KEY = 'toolroom_token'
const USER_KEY = 'toolroom_user'

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (token) => localStorage.setItem(TOKEN_KEY, token)

export function getStoredUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  } catch {
    return null
  }
}

export function setStoredUser(user) {
  if (user) localStorage.setItem(USER_KEY, JSON.stringify(user))
  else localStorage.removeItem(USER_KEY)
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

export async function api(path, { method = 'GET', body } = {}) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const options = { method, headers }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    options.body = JSON.stringify(body)
  }
  let res
  try {
    res = await fetch(`/api${path}`, options)
  } catch {
    throw new Error('Cannot reach the backend API. Is the server running?')
  }
  let data = null
  try {
    data = await res.json()
  } catch {
    /* non-JSON response */
  }
  if (!res.ok) {
    const detail = data?.detail
    let message
    if (typeof detail === 'string') message = detail
    else if (Array.isArray(detail)) message = detail.map((d) => d.msg || JSON.stringify(d)).join('; ')
    else message = `Request failed (HTTP ${res.status})`
    if (res.status === 401 && path !== '/auth/login') {
      clearAuth()
      window.dispatchEvent(new Event('toolroom:unauthorized'))
    }
    const error = new Error(message)
    error.status = res.status
    throw error
  }
  return data
}

export function queryString(params) {
  const q = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== '') q.set(k, v)
  })
  const s = q.toString()
  return s ? `?${s}` : ''
}
