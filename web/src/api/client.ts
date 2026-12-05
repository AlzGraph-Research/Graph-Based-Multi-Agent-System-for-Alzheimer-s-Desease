// Thin fetch wrapper for the FastAPI backend under /api.

const BASE = '/api'
const SESSION_KEY = 'alzgraph.session'

export class ApiError extends Error {
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(`${status}: ${detail}`)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

/** Anonymous per-browser session id, used by the backend for per-session limits. */
export function sessionId(): string {
  let sid = localStorage.getItem(SESSION_KEY)
  if (!sid) {
    sid = crypto.randomUUID()
    localStorage.setItem(SESSION_KEY, sid)
  }
  return sid
}

async function detailOf(res: Response): Promise<string> {
  try {
    const body = await res.json()
    const d = body?.detail
    return typeof d === 'string' ? d : JSON.stringify(d ?? body)
  } catch {
    return res.statusText || 'request failed'
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { 'X-Session-Id': sessionId() }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(BASE + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) throw new ApiError(res.status, await detailOf(res))
  return (await res.json()) as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body: unknown) => request<T>('POST', path, body),
}

/** Absolute API URL for links and EventSource, e.g. the report download. */
export const apiUrl = (path: string) => BASE + path
