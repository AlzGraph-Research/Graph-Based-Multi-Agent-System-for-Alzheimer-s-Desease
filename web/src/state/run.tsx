import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { useMatch, useNavigate, useSearchParams } from 'react-router'
import { api, apiUrl } from '@/api/client'
import { COLLECT_EVENTS, useEventStream } from '@/api/sse'
import { diseasePath } from '@/lib/paths'
import type { AgentName, CollectEvent, RunStatus, RunSummary, VersionMeta } from '@/api/types'

const POLL_MS = 3000

/** The live events of the selected version while it collects (or how a failed one ended). */
export interface LiveRun {
  events: CollectEvent[]
  /** meta.agents updated by the agent events received so far */
  agents: Partial<Record<AgentName, RunStatus>>
  /** from the latest event: a finished event's status, else running; meta.status before any */
  status: RunStatus
  /** the finished event has arrived */
  done: boolean
  error: string | null
}

export interface RunState {
  runs: RunSummary[]
  diseaseId: string | null
  version: number | null
  meta: VersionMeta | null
  loading: boolean
  error: string | null
  /** Select a disease/version; `replace` swaps the history entry instead of adding one. */
  setRun: (diseaseId: string, version: number, opts?: { replace?: boolean }) => void
  /** Reload GET /api/runs, e.g. after a new collection was started. */
  refresh: () => Promise<void>
  live: LiveRun | null
}

/** Versions whose events are worth following: still collecting, or failed (to show where). */
const STREAMED: RunStatus[] = ['queued', 'running', 'failed']

function liveRun(meta: VersionMeta, events: CollectEvent[], done: boolean,
                 error: string | null): LiveRun {
  const agents = { ...meta.agents }
  let status: RunStatus = meta.status
  for (const e of events) {
    if (e.type === 'agent') agents[e.agent] = e.status
    status = e.type === 'finished' ? e.status : 'running'
  }
  // a failed run stopped its running agent: never leave it spinning
  if (status === 'failed') {
    for (const [a, s] of Object.entries(agents)) {
      if (s === 'running') agents[a as AgentName] = 'failed'
    }
  }
  return { events, agents, status, done, error }
}

// oxlint-disable-next-line react/only-export-components -- context is part of this module's API
export const RunContext = createContext<RunState | null>(null)

/** The selected disease lives in the URL path (`/disease/<id>/...`), the version in `?v=<n>`;
 *  without `?v=` it is the disease's default version. Outside `/disease/*` nothing is selected. */
function select(runs: RunSummary[], d: string | null, v: string | null) {
  if (d === null) return { diseaseId: null, version: null, meta: null }
  const asked = v && Number.isInteger(Number(v)) ? Number(v) : null
  const run = runs.find((r) => r.disease_id === d)
  if (!run) return { diseaseId: d, version: asked, meta: null }
  // no finished version yet: fall back to the latest, so a collecting disease shows its progress
  const n = asked ?? run.default_version ?? run.versions[run.versions.length - 1]?.version ?? null
  const meta = run.versions.find((m) => m.version === n) ?? null
  return { diseaseId: run.disease_id, version: n, meta }
}

export function RunProvider({ children }: { children: ReactNode }) {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const pathDisease = useMatch('/disease/:diseaseId/*')?.params.diseaseId ?? null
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

  const { diseaseId, version, meta } = select(runs, pathDisease, params.get('v'))
  const collecting = meta?.status === 'queued' || meta?.status === 'running'

  // One event stream per selected run: the sidebar glyphs and the Discover progress share it.
  const url = meta && STREAMED.includes(meta.status)
    ? apiUrl(`/runs/${encodeURIComponent(meta.disease_id)}/v/${meta.version}/events`) : null
  const stream = useEventStream<CollectEvent>(url, COLLECT_EVENTS)
  const live = meta && url ? liveRun(meta, stream.events.map((e) => e.data), stream.done, stream.error)
    : null

  // The run finished: reload the runs so its final meta (and a new disease) shows everywhere.
  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- state is set after the fetch resolves
    if (collecting && stream.done) void load()
  }, [collecting, stream.done, load])

  // Without a live connection, fall back to polling while the version collects.
  useEffect(() => {
    if (!collecting || !stream.error) return
    const t = setInterval(() => void load(), POLL_MS)
    return () => clearInterval(t)
  }, [collecting, stream.error, load])

  // Another version collects (e.g. the Orchestrator's automatic follow-up of the selected
  // one, trigger "auto"): poll the runs so its status, and the end of it, show up.
  const otherLive = runs.some((r) => r.versions.some((m) =>
    (m.status === 'queued' || m.status === 'running') &&
    !(m.disease_id === meta?.disease_id && m.version === meta?.version)))
  useEffect(() => {
    if (!otherLive) return
    const t = setInterval(() => void load(), POLL_MS)
    return () => clearInterval(t)
  }, [otherLive, load])

  const setRun = useCallback((d: string, v: number, opts?: { replace?: boolean }) => {
    if (d === pathDisease) {
      setParams((p) => {
        const next = new URLSearchParams(p)
        next.set('v', String(v))
        return next
      }, { replace: opts?.replace })
    } else {
      void navigate(diseasePath(d, 'reports', v), { replace: opts?.replace })
    }
  }, [pathDisease, setParams, navigate])

  return (
    <RunContext.Provider value={{ runs, diseaseId, version, meta, loading, error, setRun,
                                 refresh: load, live }}>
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
