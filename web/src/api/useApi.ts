import { useEffect, useState } from 'react'
import { api, ApiError } from './client'

export interface ApiState<T> {
  data: T | null
  error: string | null
  loading: boolean
}

/** The readable part of a failed request: FastAPI's `detail`, else the message. */
export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.detail
  return e instanceof Error ? e.message : String(e)
}

/** GET `path` (relative to /api) whenever it changes; `null` fetches nothing.
 *  Responses for a path that is no longer current are dropped. With `keep`, the previous
 *  answer stays visible (with `loading` set) while the next one loads. */
export function useApi<T>(path: string | null, { keep = false } = {}): ApiState<T> {
  const [state, setState] = useState<{ path: string | null } & ApiState<T>>(
    { path: null, data: null, error: null, loading: false })

  useEffect(() => {
    if (path === null) return
    let live = true
    api.get<T>(path).then(
      (data) => live && setState({ path, data, error: null, loading: false }),
      (e: unknown) => live && setState({ path, data: null, error: errorText(e), loading: false }),
    )
    return () => { live = false }
  }, [path])

  if (path === null) return { data: null, error: null, loading: false }
  // Until the current path's answer arrives, report loading rather than the previous answer.
  if (state.path !== path) return { data: keep ? state.data : null, error: null, loading: true }
  return { data: state.data, error: state.error, loading: state.loading }
}
