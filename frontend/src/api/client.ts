// The one place that talks to the server: the address, the sign-in token, errors, and request().

export const BASE = import.meta.env.VITE_API_URL ?? ''
const TOKEN_KEY = 'jt_token'

export const tokenStore = {
  get: () => {
    try {
      return localStorage.getItem(TOKEN_KEY)
    } catch {
      return null
    }
  },
  set: (t: string | null) => {
    try {
      if (t) localStorage.setItem(TOKEN_KEY, t)
      else localStorage.removeItem(TOKEN_KEY)
    } catch {
      /* storage unavailable */
    }
  },
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let onUnauthorized: () => void = () => {}
export const setUnauthorizedHandler = (fn: () => void) => {
  onUnauthorized = fn
}

export async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json')
  let res: Response
  try {
    res = await fetch(BASE + path, { ...init, headers })
  } catch {
    throw new ApiError(0, "Can't reach the server. Is the backend running?")
  }
  if (res.status === 401 && token) onUnauthorized()
  if (!res.ok) {
    let msg = res.status === 502 && !res.headers.get('content-type')?.includes('json') ? "Can't reach the backend (is it running on port 8000?)" : res.statusText
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') msg = body.detail
      else if (Array.isArray(body.detail) && body.detail[0]) {
        const d = body.detail[0]
        const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : ''
        msg = `${field ? `${String(field).replace(/_/g, ' ')}: ` : ''}${String(d.msg).replace(/^Value error, /, '')}`
      }
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, msg)
  }
  return res
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await send(path, init)
  return (res.status === 204 ? undefined : await res.json()) as T
}

export const json = (body: unknown) => JSON.stringify(body)
