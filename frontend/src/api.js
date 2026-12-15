// Cookie-session fetch wrapper.
//
// The session lives in an HttpOnly cookie (`tr_session`) that the browser sends
// automatically — no token is ever stored or readable by JavaScript, which
// protects it from XSS. Every request includes the custom `X-CSRF-Protection: 1`
// header; the server requires it on cookie-authenticated POST/PATCH requests
// (CSRF defence, since cross-site forms cannot add custom headers).
//
// On a 401 from a business endpoint we emit `toolroom:unauthorized` so the App
// returns to the sign-in screen.
export async function api(path, { method = 'GET', body } = {}) {
  const headers = { 'X-CSRF-Protection': '1' }
  const options = { method, headers, credentials: 'same-origin' }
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
    if (res.status === 401 && !path.startsWith('/auth/')) {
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
