import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, ApiError } from '@/api/client'
import type { RunSummary, VersionMeta } from '@/api/types'
import { errorText } from '@/api/useApi'
import { DiseaseSearch, type PickedDisease } from '@/components/DiseaseSearch'
import { Notice } from '@/components/Notice'
import { diseasePath } from '@/lib/paths'
import { useRun } from '@/state/run'

/** The first screen: search a disease; the ones already studied are listed below. */
export function Landing() {
  const { runs, refresh } = useRun()
  const navigate = useNavigate()
  const [starting, setStarting] = useState<string | null>(null)
  const [notice, setNotice] = useState<{ tone: 'info' | 'error'; text: string } | null>(null)
  // A ref, not state: a second pick in the same tick must already see the first one.
  const busy = useRef(false)

  async function pick(d: PickedDisease) {
    if (busy.current) return
    setNotice(null)
    const ready = runs.find((r) => r.disease_id === d.id)?.default_version
    if (ready !== undefined && ready !== null) {
      navigate(diseasePath(d.id, 'discover', ready))
      return
    }
    busy.current = true
    setStarting(d.name)
    try {
      // 202: a new version is queued; 200: the disease is already collecting (or done).
      const meta = await api.post<VersionMeta>('/runs', { disease_id: d.id, disease_name: d.name })
      await refresh()
      navigate(diseasePath(meta.disease_id, 'discover', meta.version))
    } catch (e) {
      setNotice(e instanceof ApiError && e.status === 429
        ? { tone: 'info', text: e.detail }
        : { tone: 'error', text: `The collection could not start (${errorText(e)}).` })
    } finally {
      busy.current = false
      setStarting(null)
    }
  }

  return (
    <div>
      <div className="text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">
        GRAPH-BASED MULTI-AGENT DISCOVERY
      </div>
      <h1 className="mt-2 font-serif text-[2.2rem] leading-tight font-semibold">
        Discover new pathways for a disease
      </h1>
      <p className="mt-3 max-w-[44rem] text-ink-muted">
        Agents collect what public databases know about a disease, merge it into a knowledge
        graph, and propose candidate pathways with cited evidence.
      </p>
      <div className="mt-6 max-w-[44rem]">
        <DiseaseSearch onPick={(d) => void pick(d)} autoFocus />
        <p className="mt-2 text-[0.8rem] text-ink-muted">
          Picking a disease opens its discovery. A new disease is first collected by the four
          agents (5–25 minutes).
        </p>
      </div>
      {starting && <Notice className="mt-4 max-w-[44rem]">Starting the collection for {starting}…</Notice>}
      {notice && <Notice tone={notice.tone} className="mt-4 max-w-[44rem]">{notice.text}</Notice>}

      {runs.length > 0 && (
        <section className="mt-12" aria-labelledby="studied-heading">
          <h2 id="studied-heading" className="font-serif text-[1.3rem] font-semibold">Diseases studied</h2>
          <ul className="mt-4 grid gap-3 sm:grid-cols-2">
            {runs.map((r) => <li key={r.disease_id}><StudiedCard run={r} /></li>)}
          </ul>
        </section>
      )}
    </div>
  )
}

const STATUS_WORD = { ready: '● ready', collecting: '◐ collecting', failed: '✕ failed' } as const

function StudiedCard({ run }: { run: RunSummary }) {
  const latest = run.versions[run.versions.length - 1]
  const ready = run.default_version !== null
  const status = ready ? 'ready'
    : latest?.status === 'failed' ? 'failed' : 'collecting'
  const to = ready
    ? diseasePath(run.disease_id, 'reports')
    : diseasePath(run.disease_id, 'discover', latest?.version ?? null)
  return (
    <Link to={to} className="flex min-h-11 flex-col gap-1 rounded-sm border border-rule bg-panel p-4 hover:border-primary">
      <span className="font-serif text-[1.05rem] font-semibold text-ink">{run.disease_name}</span>
      <span className="text-[0.75rem] text-ink-muted">
        {run.disease_id}{latest ? ` · v${latest.version}` : ''}
      </span>
      <span className="text-[0.8rem] text-ink-muted">
        {STATUS_WORD[status]}{latest?.created_at ? ` · collected ${latest.created_at.slice(0, 10)}` : ''}
      </span>
      <span className="text-[0.85rem] text-primary">{ready ? 'Open reports →' : 'See progress →'}</span>
    </Link>
  )
}
