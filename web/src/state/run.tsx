import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '@/api/client'
import type { RunSummary, VersionMeta } from '@/api/types'

const POLL_MS = 3000

export interface RunState {
  runs: RunSummary[]
  diseaseId: string | null
  version: number | null
  meta: VersionMeta | null
  loading: boolean
  error: string | null
  setRun: (diseaseId: string, version: number) => void
}

// oxlint-disable-next-line react/only-export-components -- context is part of this module's API
export const RunContext = createContext<RunState | null>(null)

/** The selected disease/version lives in the URL (`?d=<id>&v=<n>`); the default is the
 *  first run's default version. */
function select(runs: RunSummary[], d: string | null, v: string | null) {
  const asked = v && Number.isInteger(Number(v)) ? Number(v) : null
  const run = runs.find((r) => r.disease_id === d) ?? (d ? undefined : runs[0])
  if (!run) return { diseaseId: d, version: asked, meta: null }
  const n = d && asked !== null ? asked : run.default_version
  const meta = run.versions.find((m) => m.version === n) ?? null
  return { diseaseId: run.disease_id, version: n, meta }
}

export function RunProvider({ children }: { children: ReactNode }) {
  const [params, setParams] = useSearchParams()
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setRuns(await api.get<RunSummary[]>('/runs'))
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- state is set after the fetch resolves
    void load()
  }, [load])

  const { diseaseId, version, meta } = select(runs, params.get('d'), params.get('v'))
  const live = meta?.status === 'queued' || meta?.status === 'running'

  // Keep the agent status glyphs current while the selected version is collecting.
  useEffect(() => {
    if (!live) return
    const t = setInterval(() => void load(), POLL_MS)
    return () => clearInterval(t)
  }, [live, load])

  const setRun = useCallback((d: string, v: number) => {
    setParams((p) => {
      const next = new URLSearchParams(p)
      next.set('d', d)
      next.set('v', String(v))
      return next
    })
  }, [setParams])

  return (
    <RunContext.Provider value={{ runs, diseaseId, version, meta, loading, error, setRun }}>
      {children}
    </RunContext.Provider>
  )
}

// oxlint-disable-next-line react/only-export-components -- the hook belongs with its provider
export function useRun(): RunState {
  const ctx = useContext(RunContext)
  if (!ctx) throw new Error('useRun must be used inside <RunProvider>')
  return ctx
}
