import { useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, useParams } from 'react-router'
import { apiUrl } from '@/api/client'
import type { DiscoveryDoc, DiscoveryEvent, ReportDoc } from '@/api/types'
import { useEventStream } from '@/api/sse'
import { useApi } from '@/api/useApi'
import { Notice } from '@/components/Notice'
import { ProgressTimeline } from '@/components/ProgressTimeline'
import { usePrintSwap } from '@/components/CytoGraph'
import { Blocks } from '@/components/report/Blocks'
import { sectionAnchor } from '@/components/report/anchors'
import { Toc } from '@/components/report/Toc'
import { GENE_METHOD_NAMES, IN_SILICO_LINE } from '@/lib/format'
import { diseasePath } from '@/lib/paths'
import { useDiseaseLink } from '@/state/links'
import { RunContext } from '@/state/run'

/** One explained report of a discovery, in the journal style with a sticky contents column. */
export function Report() {
  const { discoveryId = '', diseaseId = '' } = useParams()
  // Keyed by id: another report starts empty instead of showing the previous one meanwhile.
  return <ReportFor key={discoveryId} discoveryId={discoveryId} routeDiseaseId={diseaseId} />
}

/** A report opened by URL shows its own disease and version in the sidebar. Replaces the
 *  history entry, so Back still leaves the report. Runs once per report, not on every
 *  sidebar change made while reading it. */
function useSelectReportRun(diseaseId: string | undefined, version: number | undefined) {
  const run = useContext(RunContext)
  const setRun = run?.setRun
  const selected = run ? `${run.diseaseId}:${run.version}` : null
  const done = useRef(false)
  useEffect(() => {
    if (done.current || !setRun || !diseaseId || version === undefined) return
    done.current = true
    if (selected !== `${diseaseId}:${version}`) setRun(diseaseId, version, { replace: true })
  }, [setRun, selected, diseaseId, version])
}

function ReportFor({ discoveryId, routeDiseaseId }: { discoveryId: string; routeDiseaseId: string }) {
  const link = useDiseaseLink()
  const [reload, setReload] = useState(0)
  const path = `/discoveries/${encodeURIComponent(discoveryId)}${reload ? `?r=${reload}` : ''}`
  const { data, error, loading } = useApi<DiscoveryDoc>(path, { keep: true })
  const refresh = useCallback(() => setReload((n) => n + 1), [])
  // A report opened under another disease is moved to its own (below), not selected here.
  const inRoute = data?.disease_id === routeDiseaseId
  useSelectReportRun(inRoute ? data?.disease_id : undefined, data?.version)

  const back = (
    <Link to={link('reports')} className="text-[0.8rem] text-primary underline-offset-2 hover:underline">
      ← All reports
    </Link>
  )
  if (error) return <>{back}<Notice tone="error" className="mt-4">The report could not be loaded ({error}).</Notice></>
  if (!data) return loading ? <Notice>Loading the report…</Notice> : null
  if (!inRoute) {
    return <Navigate replace to={diseasePath(data.disease_id, `reports/${encodeURIComponent(discoveryId)}`, data.version)} />
  }

  if (data.status === 'queued' || data.status === 'running') {
    return (
      <article>
        {back}
        <h1 className="mt-3 font-serif text-[1.9rem] leading-tight font-semibold">The agents are still working</h1>
        <p className="mt-2 mb-4 text-[0.88rem] text-ink-muted">
          This discovery of {data.disease_name} v{data.version} started {data.created_at.slice(0, 16).replace('T', ' ')} UTC.
          A discovery takes about 1–2 minutes; the report appears here when it is ready.
        </p>
        <LiveProgress id={data.id} onFinished={refresh} />
      </article>
    )
  }
  if (!data.report) {
    return (
      <article>
        {back}
        <Notice tone="error" className="mt-4">
          This discovery failed{data.error ? ` (${data.error})` : ''}, so there is no report.
        </Notice>
      </article>
    )
  }
  return <ReportView doc={data} report={data.report} back={back} />
}

function LiveProgress({ id, onFinished }: { id: string; onFinished: () => void }) {
  const { events, done, error } = useEventStream<DiscoveryEvent>(
    apiUrl(`/discoveries/${encodeURIComponent(id)}/events`))
  useEffect(() => { if (done) onFinished() }, [done, onFinished])
  return (
    <>
      <ProgressTimeline events={events.map((e) => e.data)} />
      {error && !done && <Notice tone="error" className="mt-4">{error} Reload the page to try again.</Notice>}
    </>
  )
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

function ReportView({ doc, report, back }: { doc: DiscoveryDoc; report: ReportDoc; back: ReactNode }) {
  const refs = useMemo(() => Object.fromEntries(
    report.sections.flatMap((s) => s.blocks).flatMap((b) => b.type === 'references' ? b.items : [])
      .map((i) => [i.pmid, i.n])), [report])
  const f = report.focus
  const used = (doc.result?.candidates as { method?: string } | undefined)?.method ?? f.method
  // Without a chosen method the flow starts from the best one by evaluation; only an
  // Orchestrator rerank changes it afterwards.
  const reranked = doc.result?.decision?.action === 'rerank_degree_normalised'
  const why = reranked ? ' (chosen by the Orchestrator)' : f.method ? '' : ' (best by evaluation)'
  const method = used ? `${GENE_METHOD_NAMES[used] ?? used}${why}` : 'best by evaluation'
  usePrintSwap()
  const nCards = doc.result?.cards.length

  return (
    <div className="report grid grid-cols-[11rem_minmax(0,1fr)] gap-x-10">
      <aside className="report-toc">
        <div className="sticky top-8">
          <div className="mb-5">{back}</div>
          <Toc sections={report.sections} />
        </div>
      </aside>
      <article className="min-w-0">
        <header className="mb-8 border-b border-rule pb-5">
          <div className="text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">
            REPORT · {report.disease_name.toUpperCase()} · {report.disease_id} · VERSION {report.version}
          </div>
          <h1 className="mt-1 font-serif text-[2.1rem] leading-tight font-semibold">{report.title}</h1>
          <p className="report-in-silico mt-2 font-serif text-[0.98rem] text-ink-muted italic">{report.in_silico || IN_SILICO_LINE}</p>
          <p className="mt-3 text-[0.8rem] leading-relaxed text-ink">
            <span className="text-ink-muted">Focus: </span>
            {f.keywords.length ? <>keywords <b className="font-semibold">{f.keywords.join(', ')}</b></> : 'no keywords'}
            {' · '}method {method}
            {' · '}hub genes {f.exclude_hubs ? 'excluded' : 'included'}
            {' · '}{plural(f.n_candidates, 'candidate')}
            {' · '}{nCards !== undefined ? `${nCards} of ${f.n_cards} cards accepted` : plural(f.n_cards, 'card')}
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[0.8rem] text-ink-muted">
            <span>Generated {report.generated_at.slice(0, 10)}</span>
            <a href={apiUrl(`/discoveries/${encodeURIComponent(doc.id)}/report.md`)} download
               className="report-actions inline-flex h-8 items-center rounded-sm border border-rule bg-white px-3 font-medium text-primary hover:bg-panel">
              Download Markdown
            </a>
            <button type="button" onClick={() => window.print()}
                    className="report-actions inline-flex h-8 cursor-pointer items-center rounded-sm border border-rule bg-white px-3 font-medium text-primary hover:bg-panel">
              Download PDF
            </button>
          </div>
        </header>

        {report.sections.map((s) => (
          <section key={s.id} aria-labelledby={sectionAnchor(s.id)} className="mb-10">
            <h2 id={sectionAnchor(s.id)} className="mb-3 scroll-mt-6 font-serif text-[1.45rem] font-semibold">
              {s.number && <>{s.number}. </>}{s.title}
            </h2>
            <Blocks blocks={s.blocks} refs={refs} bullets={s.id === 'limitations'} />
          </section>
        ))}
      </article>
    </div>
  )
}
