import { useEffect, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { api, ApiError, apiUrl } from '@/api/client'
import type { DiscoverReply, DiscoveryEvent, Focus, VersionDetail, VersionMeta } from '@/api/types'
import { errorText, useApi } from '@/api/useApi'
import { useEventStream } from '@/api/sse'
import { DiseaseSearch, type PickedDisease } from '@/components/DiseaseSearch'
import { Notice } from '@/components/Notice'
import { PageHeader } from '@/components/PageHeader'
import { ProgressTimeline } from '@/components/ProgressTimeline'
import { RunProgress } from '@/components/RunProgress'
import { GENE_METHOD_NAMES, IN_SILICO_LINE } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useDiseaseLink } from '@/state/links'
import { useRun } from '@/state/run'
import { runProblem } from '@/state/runStatus'

const STEP_NAMES = ['DISEASE', 'FOCUS', 'RUN'] as const
const DEFAULT_FOCUS: Focus = {
  keywords: [], method: null, exclude_hubs: false, n_candidates: 10, n_cards: 5,
}

const clamp = (v: number, lo: number, hi: number) =>
  Number.isFinite(v) ? Math.min(hi, Math.max(lo, Math.round(v))) : lo

/** The discovery wizard: 1 disease, 2 focus, 3 the agents running live; then the report. */
export function Discover() {
  const run = useRun()
  const [step, setStep] = useState(1)
  const [focus, setFocus] = useState<Focus>(DEFAULT_FOCUS)
  const [jobId, setJobId] = useState<string | null>(null)

  // Another run selected in the sidebar: start again from step 1. A run chosen in step 1
  // itself keeps the step it asked for.
  const runKey = `${run.diseaseId}|${run.version}`
  const [seenRun, setSeenRun] = useState(runKey)
  const [chosen, setChosen] = useState<string | null>(null)
  if (seenRun !== runKey && !jobId) {
    setSeenRun(runKey)
    if (runKey !== chosen) setStep(1)
  }

  const choose = (diseaseId: string, version: number, next: 1 | 2) => {
    setChosen(`${diseaseId}|${version}`)
    run.setRun(diseaseId, version)
    setStep(next)
  }

  const titles = ['Which disease?', 'What should the agents look for?', 'The agents are working']
  return (
    <article>
      <PageHeader eyebrow="3 · DISCOVER" title="Discover new pathways" />
      <div className="mt-2 mb-6 text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">
        STEP {step} OF 3 · {STEP_NAMES[step - 1]}
      </div>
      <h2 className="mb-4 font-serif text-[1.45rem] leading-tight font-semibold">{titles[step - 1]}</h2>
      {step === 1 && <DiseaseStep onNext={() => setStep(2)} choose={choose} />}
      {step === 2 && (
        <FocusStep focus={focus} setFocus={setFocus} onBack={() => setStep(1)}
                   onStarted={(id) => { setJobId(id); setStep(3) }} />
      )}
      {step === 3 && jobId && <RunStep id={jobId} />}
      <p className="caption mt-10 border-t border-rule pt-3 italic">{IN_SILICO_LINE}</p>
    </article>
  )
}

/** Versions shown as a collection in progress (or how it failed) instead of a ready run. */
const COLLECTING: VersionMeta['status'][] = ['queued', 'running', 'failed']

function DiseaseStep({ onNext, choose }: {
  onNext: () => void
  choose: (diseaseId: string, version: number, next: 1 | 2) => void
}) {
  const run = useRun()
  const { state } = useLocation()
  const [starting, setStarting] = useState<string | null>(null)
  const [notice, setNotice] = useState<{ tone: 'info' | 'error'; text: string } | null>(null)
  const collecting = run.meta !== null && COLLECTING.includes(run.meta.status)
  const problem = collecting ? null : runProblem(run)

  async function pick(d: PickedDisease) {
    setNotice(null)
    const ready = run.runs.find((r) => r.disease_id === d.id)?.default_version
    if (ready !== undefined && ready !== null) {
      choose(d.id, ready, 2)
      return
    }
    setStarting(d.name)
    try {
      // 202: a new version is queued; 200: the disease is already collecting (or done).
      const meta = await api.post<VersionMeta>('/runs', { disease_id: d.id, disease_name: d.name })
      await run.refresh()
      choose(meta.disease_id, meta.version, meta.status === 'done' ? 2 : 1)
    } catch (e) {
      setNotice(e instanceof ApiError && e.status === 429
        ? { tone: 'info', text: e.detail }
        : { tone: 'error', text: `The collection could not start (${errorText(e)}).` })
    } finally {
      setStarting(null)
    }
  }

  return (
    <>
      <div className="prose-serif max-w-[44rem]">
        <p>
          A discovery works on one collected run: its knowledge graph, rankings and evidence papers.
          Alzheimer disease is collected already. Search for any other disease in Open Targets:
          one that is <i>ready</i> can be explored straight away, and for a new one the four
          collection agents gather its data first.
        </p>
      </div>
      <div className="mt-4">
        <DiseaseSearch onPick={(d) => void pick(d)}
                       autoFocus={Boolean((state as { focusSearch?: boolean } | null)?.focusSearch)} />
      </div>
      {starting && <Notice className="mt-4 max-w-[44rem]">Starting the collection for {starting}…</Notice>}
      {notice && <Notice tone={notice.tone} className="mt-4 max-w-[44rem]">{notice.text}</Notice>}

      {collecting && run.meta && <CollectStep meta={run.meta} onDone={onNext} />}
      {!collecting && (
        <>
          {run.meta && (
            <dl className="mt-6 grid max-w-md grid-cols-[7rem_1fr] gap-y-1 border-y border-rule py-3 text-[0.88rem]">
              <dt className="text-ink-muted">Disease</dt>
              <dd><b className="font-semibold">{run.meta.disease_name}</b> <span className="text-ink-muted">{run.meta.disease_id}</span></dd>
              <dt className="text-ink-muted">Version</dt>
              <dd>v{run.meta.version} · collected {run.meta.created_at.slice(0, 10)}</dd>
            </dl>
          )}
          {problem && <Notice tone={problem.tone} className="mt-4">{problem.text}</Notice>}
          <div className="mt-6">
            <Button onClick={onNext} disabled={problem !== null}>
              {run.meta ? `Next with ${run.meta.disease_name} →` : 'Next →'}
            </Button>
          </div>
        </>
      )}
    </>
  )
}

/** A new disease being collected: the agents' live progress; step 2 opens when it is done. */
function CollectStep({ meta, onDone }: { meta: VersionMeta; onDone: () => void }) {
  const { live, refresh } = useRun()
  const status = live?.status ?? meta.status
  const done = live?.done === true && status === 'done'

  useEffect(() => {
    if (done) onDone()
  }, [done, onDone])

  return (
    <section className="mt-8" aria-labelledby="collect-heading">
      <h3 id="collect-heading" className="font-serif text-[1.2rem] font-semibold">
        {status === 'failed' ? 'Collection failed' : 'Collecting'}: {meta.disease_name}{' '}
        <span className="font-sans text-[0.8rem] font-normal text-ink-muted">{meta.disease_id} · v{meta.version}</span>
      </h3>
      {status !== 'failed' && (
        <p className="mt-1 mb-4 max-w-[44rem] text-[0.88rem] text-ink-muted">
          Usually 5–25 minutes, depending on how much is known about the disease. You can leave
          this page: the sidebar shows each agent’s status, and the disease stays selected.
        </p>
      )}
      <div className={status === 'failed' ? 'mt-4' : undefined}>
        <RunProgress events={live?.events ?? []} status={status}
                     diseaseId={meta.disease_id} version={meta.version} />
      </div>
      {live?.error && !live.done && (
        <Notice className="mt-4 max-w-[44rem]">
          The live connection was lost. The collection keeps running; the status is checked every
          few seconds instead.{' '}
          <button type="button" onClick={() => void refresh()} className="text-primary underline-offset-2 hover:underline">
            Check now
          </button>
        </Notice>
      )}
    </section>
  )
}

/** The API's bounds on the focus keywords (discovery/schemas.py Focus). */
const MAX_KEYWORDS = 10
const MAX_KEYWORD_CHARS = 60

/** `keywords` plus the comma-separated words of `raw`: no duplicates (ignoring case), each
 *  cut to 60 characters, at most 10. */
function withKeywords(keywords: string[], raw: string): string[] {
  const out = [...keywords]
  for (const w of raw.split(',').map((x) => x.trim().slice(0, MAX_KEYWORD_CHARS)).filter(Boolean)) {
    if (!out.some((k) => k.toLowerCase() === w.toLowerCase())) out.push(w)
  }
  return out.slice(0, MAX_KEYWORDS)
}

function FocusStep({ focus, setFocus, onBack, onStarted }: {
  focus: Focus
  setFocus: (f: Focus) => void
  onBack: () => void
  onStarted: (id: string) => void
}) {
  const run = useRun()
  const path = run.diseaseId && run.version !== null
    ? `/runs/${encodeURIComponent(run.diseaseId)}/v/${run.version}` : null
  const best = useApi<VersionDetail>(path).data?.overview?.best_gene
  const [draft, setDraft] = useState('')
  const [refusal, setRefusal] = useState<{ text: string; tone: 'info' | 'error' } | null>(null)
  const [sending, setSending] = useState(false)

  const set = (patch: Partial<Focus>) => setFocus({ ...focus, ...patch })
  const addKeywords = (raw: string) => {
    set({ keywords: withKeywords(focus.keywords, raw) })
    setDraft('')
  }
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if ((e.key === 'Enter' || e.key === ',') && draft.trim()) {
      e.preventDefault()
      addKeywords(draft)
    } else if (e.key === 'Backspace' && !draft && focus.keywords.length) {
      set({ keywords: focus.keywords.slice(0, -1) })
    }
  }

  async function start() {
    setSending(true)
    setRefusal(null)
    // A keyword still being typed counts too.
    const keywords = draft.trim() ? withKeywords(focus.keywords, draft) : focus.keywords
    try {
      const reply = await api.post<DiscoverReply>('/discoveries', {
        disease_id: run.diseaseId, version: run.version, focus: { ...focus, keywords },
      })
      if ('discovery_id' in reply) onStarted(reply.discovery_id)
      else setRefusal({ text: reply.message, tone: 'info' })
    } catch (e) {
      setRefusal({ text: `The discovery could not start (${errorText(e)}).`, tone: 'error' })
    } finally {
      setSending(false)
    }
  }

  return (
    <>
      <div className="grid max-w-[44rem] gap-5 text-[0.88rem]">
        <Field label="Mechanism keywords" htmlFor="kw"
               hint="Optional. Only genes in pathways whose names match a keyword are ranked, e.g. inflammation, lipid, synapse.">
          <div className="flex min-h-9 flex-wrap items-center gap-1.5 rounded-sm border border-input bg-white px-2 py-1 focus-within:border-primary">
            {focus.keywords.map((k) => (
              <span key={k} className="inline-flex items-center gap-1 rounded-sm border border-rule bg-panel px-1.5 py-px text-[0.8rem]">
                {k}
                <button type="button" aria-label={`Remove ${k}`} className="text-ink-muted hover:text-ink"
                        onClick={() => set({ keywords: focus.keywords.filter((x) => x !== k) })}>×</button>
              </span>
            ))}
            <input id="kw" value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey}
                   onBlur={() => draft.trim() && addKeywords(draft)}
                   placeholder={focus.keywords.length ? '' : 'Type a keyword and press Enter'}
                   className="h-7 min-w-40 flex-1 outline-none" />
          </div>
        </Field>

        <Field label="Ranking method" htmlFor="method"
               hint="How candidate genes are ranked around the known disease genes.">
          <select id="method" value={focus.method ?? ''}
                  onChange={(e) => set({ method: e.target.value || null })}
                  className="h-9 w-80 rounded-sm border border-input bg-white px-2 outline-none focus:border-primary">
            <option value="">Best by evaluation{best ? ` (${best})` : ''}</option>
            {Object.entries(GENE_METHOD_NAMES).map(([k, name]) => (
              <option key={k} value={k}>{name} ({k})</option>
            ))}
          </select>
        </Field>

        <label className="flex items-start gap-2">
          <input type="checkbox" checked={focus.exclude_hubs} className="mt-1 accent-primary"
                 onChange={(e) => set({ exclude_hubs: e.target.checked })} />
          <span>
            Exclude hub genes
            <span className="block text-[0.75rem] text-ink-muted">
              Hubs interact with very many proteins and rank high for that reason alone.
            </span>
          </span>
        </label>

        <div className="flex flex-wrap gap-8">
          <Field label="Candidates" htmlFor="ncand" hint="Genes in the ranking, 1–25.">
            <input id="ncand" type="number" min={1} max={25} value={focus.n_candidates}
                   onChange={(e) => set({ n_candidates: clamp(Number(e.target.value), 1, 25) })}
                   className="h-9 w-24 rounded-sm border border-input bg-white px-2 tabular-nums outline-none focus:border-primary" />
          </Field>
          <Field label="Hypothesis cards" htmlFor="ncards" hint="Top candidates explained, 0–5.">
            <input id="ncards" type="number" min={0} max={5} value={focus.n_cards}
                   onChange={(e) => set({ n_cards: clamp(Number(e.target.value), 0, 5) })}
                   className="h-9 w-24 rounded-sm border border-input bg-white px-2 tabular-nums outline-none focus:border-primary" />
          </Field>
        </div>
      </div>

      {refusal && <Notice tone={refusal.tone} className="mt-5 max-w-[44rem]">{refusal.text}</Notice>}
      <div className="mt-6 flex items-center gap-4">
        <Button onClick={() => void start()} disabled={sending}>
          {sending ? 'Starting…' : 'Run agents →'}
        </Button>
        <button type="button" onClick={onBack} className="text-[0.88rem] text-ink-muted underline-offset-2 hover:underline">
          ← Back
        </button>
      </div>
      <p className="caption mt-3 max-w-[44rem]">
        A discovery takes about 1–2 minutes and counts against today’s question limit of the public demo.
      </p>
    </>
  )
}

function RunStep({ id }: { id: string }) {
  const navigate = useNavigate()
  const link = useDiseaseLink()
  const { events, done, error } = useEventStream<DiscoveryEvent>(
    apiUrl(`/discoveries/${encodeURIComponent(id)}/events`))
  const data = events.map((e) => e.data)
  const finished = data.find((e) => e.type === 'finished')
  const ok = done && finished?.status === 'done'

  useEffect(() => {
    if (ok) void navigate(link(`reports/${encodeURIComponent(id)}`))
  }, [ok, id, link, navigate])

  return (
    <>
      <p className="mb-4 max-w-[44rem] text-[0.88rem] text-ink-muted">
        This takes about 1–2 minutes. You can stay here and the report opens when it is ready, or
        leave: it will appear under{' '}
        <Link to={link('reports')} className="text-primary underline-offset-2 hover:underline">Reports</Link>.
      </p>
      <ProgressTimeline events={data} />
      {error && !done && <Notice tone="error" className="mt-4">{error} The discovery keeps running; open it later from Reports.</Notice>}
      {finished && finished.status !== 'done' && (
        <Notice tone="error" className="mt-4">
          The discovery failed{finished.error ? ` (${finished.error})` : ''}.
        </Notice>
      )}
    </>
  )
}

function Field({ label, htmlFor, hint, children }: {
  label: string
  htmlFor: string
  hint?: string
  children: ReactNode
}) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={htmlFor} className="font-medium">{label}</label>
      {children}
      {hint && <span className="text-[0.75rem] text-ink-muted">{hint}</span>}
    </div>
  )
}

function Button({ onClick, disabled, children }: {
  onClick: () => void
  disabled?: boolean
  children: ReactNode
}) {
  return (
    <button type="button" onClick={onClick} disabled={disabled}
            className={cn('inline-flex h-9 items-center rounded-sm bg-primary px-4 text-[0.88rem] font-medium text-primary-foreground',
                          disabled ? 'cursor-not-allowed opacity-50' : 'hover:opacity-90')}>
      {children}
    </button>
  )
}
