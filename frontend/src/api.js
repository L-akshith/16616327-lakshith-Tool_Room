// Tiny fetch wrapper. Every mutating call carries the logged-in user name
// ("actor"), which the backend stores in the audit trail.
export const ACTOR = 'Tool Room Clerk'

export async function api(path, { method = 'GET', body } = {}) {
  const options = { method, headers: {} }
  if (body !== undefined) {
    options.headers['Content-Type'] = 'application/json'
    options.body = JSON.stringify({ ...body, actor: ACTOR })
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
    throw new Error(message)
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
