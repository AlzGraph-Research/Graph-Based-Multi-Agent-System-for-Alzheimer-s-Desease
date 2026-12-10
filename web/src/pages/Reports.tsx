import { Link } from 'react-router'
import type { DiscoveryStatus, DiscoverySummary, Focus, VersionDetail } from '@/api/types'
import { useApi } from '@/api/useApi'
import { JournalTable, type Column } from '@/components/JournalTable'
import { Notice } from '@/components/Notice'
import { PageHeader } from '@/components/PageHeader'
import { StatRow } from '@/components/StatRow'
import { GENE_METHOD_NAMES, IN_SILICO_LINE } from '@/lib/format'
import { useDiseaseLink } from '@/state/links'
import { useRun } from '@/state/run'
import { runProblem } from '@/state/runStatus'

const STATUS_WORD: Record<DiscoveryStatus, string> = {
  done: '● done', running: '◐ running', queued: '○ waiting', failed: '✕ failed',
}

/** "lipid, synapse · Shortest paths · hubs excluded · 10 candidates" */
function focusSummary(f: Focus): string {
  return [
    f.keywords.length ? f.keywords.join(', ') : 'all pathways',
    f.method ? GENE_METHOD_NAMES[f.method] ?? f.method : 'best method',
    ...(f.exclude_hubs ? ['hubs excluded'] : []),
    `${f.n_candidates} candidates`,
  ].join(' · ')
}

/** What the selected run holds: the graph's counts and the best methods by evaluation. */
function RunOverview() {
  const run = useRun()
  const problem = runProblem(run)
  const path = problem ? null : `/runs/${encodeURIComponent(run.diseaseId!)}/v/${run.version}`
  const { data, error, loading } = useApi<VersionDetail>(path)
  const ov = data?.overview
  return (
    <section className="mt-6" aria-label="Run overview">
      {problem && <Notice tone={problem.tone}>{problem.text}</Notice>}
      {loading && <Notice>Loading the run overview…</Notice>}
      {error && <Notice tone="error">The server could not load this run ({error}).</Notice>}
      {ov && (
        <StatRow items={[
          { label: 'Genes in the graph', value: ov.counts.genes },
          { label: 'Seed genes', value: ov.counts.seeds },
          { label: 'Novel candidates', value: ov.counts.novel },
          { label: 'Pathways', value: ov.counts.pathways },
          { label: 'Interactions', value: ov.counts.ppi_edges },
          { label: 'Evidence papers', value: ov.counts.papers },
        ]} />
      )}
      {ov && (
        <p className="caption -mt-3 mb-4">
          Data retrieved {ov.retrieved_at.slice(0, 10)}. Best methods by evaluation: genes <b>{ov.best_gene}</b>,
          pathways <b>{ov.best_pw}</b>.
        </p>
      )}
    </section>
  )
}

/** Every discovery of the selected disease, newest first. */
export function Reports() {
  const run = useRun()
  const link = useDiseaseLink()
  const path = run.diseaseId ? `/discoveries?disease_id=${encodeURIComponent(run.diseaseId)}` : null
  const { data, error, loading } = useApi<DiscoverySummary[]>(path)
  const defaultVersion = run.runs.find((r) => r.disease_id === run.diseaseId)?.default_version ?? null
  // The API lists newest first; the newest finished discovery of the default version is the default report.
  const defaultId = data?.find((d) => d.version === defaultVersion && d.status === 'done')?.id

  const columns: Column<DiscoverySummary>[] = [
    { key: 'date', label: 'Date', render: (d) => (
      <span className="whitespace-nowrap">{d.created_at.slice(0, 16).replace('T', ' ')}</span>) },
    { key: 'report', label: 'Report', render: (d) => (
      <>
        <Link to={link(`reports/${encodeURIComponent(d.id)}`)} className="font-medium text-primary underline-offset-2 hover:underline">
          {d.status === 'done' ? 'Candidate mechanisms' : d.status === 'failed' ? 'Failed discovery' : 'Discovery in progress'}
        </Link>
        {d.id === defaultId && (
          <span className="ml-2 rounded-sm border border-primary/40 bg-primary/5 px-1.5 py-px text-[0.7rem] font-medium text-primary">
            Default report
          </span>
        )}
        <div className="text-[0.75rem] text-ink-muted">{focusSummary(d.focus)}</div>
      </>
    ) },
    { key: 'version', label: 'Version', num: true, render: (d) => `v${d.version}` },
    { key: 'cards', label: 'Cards', num: true, render: (d) => (d.status === 'done' ? d.n_cards : '–') },
    { key: 'status', label: 'Status', render: (d) => (
      <span className="whitespace-nowrap">{STATUS_WORD[d.status] ?? d.status}</span>) },
  ]

  return (
    <article>
      <PageHeader eyebrow="REPORTS" title="Reports" />
      <div className="prose-serif max-w-[44rem]">
        <p>
          Each discovery produces an explained report: the data, the knowledge graph, the evaluation
          of the ranking methods, the candidate genes and pathways, and hypothesis cards whose
          citations a Critic agent has checked.
        </p>
      </div>
      <RunOverview />
      {!path && !run.loading && <Notice className="mt-4">Choose a run in the sidebar to see its reports.</Notice>}
      {loading && <Notice className="mt-4">Loading the reports…</Notice>}
      {error && <Notice tone="error" className="mt-4">The reports could not be loaded ({error}).</Notice>}
      {data && data.length === 0 && (
        <div className="mt-6 border-l-2 border-rule bg-panel px-4 py-3 text-[0.88rem]">
          <p>There is no report for {run.meta?.disease_name ?? run.diseaseId} yet.</p>
          <p className="mt-1 text-ink-muted">
            A report is written by a discovery: choose a focus (keywords, ranking method, number of
            candidates) and the agents rank genes, write cited hypotheses and assemble the report in
            about 1–2 minutes.
          </p>
          <Link to={link('discover')}
                className="mt-3 inline-flex h-9 items-center rounded-sm bg-primary px-4 font-medium text-primary-foreground hover:opacity-90">
            Start a discovery →
          </Link>
        </div>
      )}
      {data && data.length > 0 && (
        <div className="mt-6">
          <JournalTable number={1} columns={columns} rows={data} rowKey={(d) => d.id}
                        caption={`Discoveries for ${data[0].disease_name}, newest first.${
                          defaultId ? ` The default report is the newest one for the default version (v${defaultVersion}).` : ''}`} />
        </div>
      )}
      <p className="caption mt-10 border-t border-rule pt-3 italic">{IN_SILICO_LINE}</p>
    </article>
  )
}
