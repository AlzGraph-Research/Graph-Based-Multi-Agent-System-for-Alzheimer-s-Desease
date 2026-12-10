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
    <div className="mx-auto max-w-[760px] pt-4 sm:pt-12">
      <div className="text-[0.7rem] font-medium tracking-[0.12em] text-ink-muted">
        GRAPH-BASED MULTI-AGENT DISCOVERY
      </div>
      <h1 className="mt-3 font-serif text-[2.1rem] leading-[1.12] font-semibold tracking-[-0.01em] text-ink sm:text-[2.75rem]">
        Discover new pathways for a disease
      </h1>
      <p className="mt-4 max-w-[40rem] font-serif text-[1.125rem] leading-[1.6] text-ink-muted">
        Agents collect what public databases know about a disease, merge it into a knowledge
        graph, and propose candidate pathways with cited evidence.
      </p>
      <div className="mt-8">
        <DiseaseSearch onPick={(d) => void pick(d)} autoFocus />
        <p className="-mt-1 text-[0.8rem] leading-snug text-ink-muted">
          Picking a disease opens its discovery. A new disease is first collected by the four
          agents (5–25 minutes).
        </p>
      </div>
      {starting && <Notice className="mt-4">Starting the collection for {starting}…</Notice>}
      {notice && <Notice tone={notice.tone} className="mt-4">{notice.text}</Notice>}

      {runs.length > 0 && (
        <section className="mt-14" aria-labelledby="studied-heading">
          <div className="flex items-baseline justify-between border-b-[1.5px] border-[var(--az-rule)] pb-2">
            <h2 id="studied-heading" className="font-serif text-[1.35rem] font-semibold text-ink">Diseases studied</h2>
            <span className="text-[0.8rem] text-ink-muted tabular-nums">{runs.length}</span>
          </div>
          <ul className="mt-5 grid grid-cols-[repeat(auto-fill,minmax(min(320px,100%),1fr))] gap-3">
            {runs.map((r) => <li key={r.disease_id}><StudiedCard run={r} /></li>)}
          </ul>
        </section>
      )}
    </div>
  )
}

const STATUS_WORD = {
  ready: { text: 'studied', className: 'text-ok' },
  collecting: { text: 'collecting', className: 'text-primary' },
  failed: { text: 'failed', className: 'text-destructive' },
} as const

function StudiedCard({ run }: { run: RunSummary }) {
  const latest = run.versions[run.versions.length - 1]
  const ready = run.default_version !== null
  // the version the card opens: the default one when finished, else the latest
  const shown = (ready ? run.versions.find((m) => m.version === run.default_version) : null) ?? latest
  const status = ready ? 'ready'
    : latest?.status === 'failed' ? 'failed' : 'collecting'
  const to = ready
    ? diseasePath(run.disease_id, 'reports')
    : diseasePath(run.disease_id, 'discover', latest?.version ?? null)
  const word = STATUS_WORD[status]
  return (
    <Link to={to}
          className="group flex h-full min-h-11 flex-col gap-1.5 rounded-sm border border-rule bg-panel px-5 py-4 transition-colors hover:border-primary focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
      <span className="font-serif text-[1.15rem] leading-snug font-semibold text-ink">{run.disease_name}</span>
      <span className="text-[0.75rem] text-ink-muted tabular-nums">
        {run.disease_id}{shown ? ` · v${shown.version}` : ''}
        {shown?.created_at ? ` · ${shown.created_at.slice(0, 10)}` : ''}
      </span>
      <span className={`text-[0.8rem] font-medium ${word.className}`}>{word.text}</span>
      <span className="mt-auto pt-2 text-[0.85rem] font-medium text-primary group-hover:underline underline-offset-2">
        {ready ? 'Open reports →' : 'See progress →'}
      </span>
    </Link>
  )
}
