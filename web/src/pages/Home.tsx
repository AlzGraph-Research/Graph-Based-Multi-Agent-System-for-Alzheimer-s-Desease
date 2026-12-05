import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import type { RunStatus, VersionDetail, VersionMeta } from '@/api/types'
import { useApi } from '@/api/useApi'
import { JournalTable, type Column } from '@/components/JournalTable'
import { Notice } from '@/components/Notice'
import { PageHeader } from '@/components/PageHeader'
import { StatRow } from '@/components/StatRow'
import { fmt, IN_SILICO_LINE, versionOrigin } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useRun } from '@/state/run'
import { runProblem } from '@/state/runStatus'

interface Step {
  step: string
  requirement: string
  system: ReactNode
  pages: { to: string; label: string }[]
}

/** Project 3's requirements, in the order of the sidebar. */
const STEPS: Step[] = [
  {
    step: '1 · Collect',
    requirement: 'Collect data with one agent per source',
    system: <>Four agents: <b>Open Targets</b> (disease–gene associations), <b>STRING</b>{' '}
      (protein–protein interactions), <b>Pathways</b> (Reactome and KEGG) and <b>PubMed</b>{' '}
      (literature co-mentions and evidence papers).</>,
    pages: [
      { to: '/collect/opentargets', label: 'Open Targets' },
      { to: '/collect/string', label: 'STRING' },
      { to: '/collect/pathways', label: 'Pathways' },
      { to: '/collect/pubmed', label: 'PubMed' },
    ],
  },
  {
    step: '2 · Graph',
    requirement: 'Merge the sources into one knowledge graph',
    system: <>Genes, pathways and the disease become nodes; interactions and pathway membership
      become edges. Strongly associated genes are marked as <i>seeds</i>.</>,
    pages: [{ to: '/graph', label: 'Knowledge graph' }],
  },
  {
    step: '3 · Discover',
    requirement: 'Rank candidates with graph algorithms',
    system: <>Genes and pathways near the seeds are ranked by <b>random walk with restart</b>,
      <b> shortest paths</b> and <b>Adamic-Adar link prediction</b>; agents turn the best
      candidates into hypotheses.</>,
    pages: [{ to: '/discover', label: 'New pathways' }],
  },
  {
    step: '4 · Results',
    requirement: 'Evaluate, and report with citations',
    system: <>Each method is <b>evaluated by hiding known links</b>: some seed genes are hidden
      and we measure how well the method finds them again. A <b>cited report</b> explains the
      candidates; only papers a Critic agent accepted are cited.</>,
    pages: [
      { to: '/reports', label: 'Reports & evaluation' },
      { to: '/ask', label: 'Ask the agents' },
    ],
  },
]

const STATUS_WORD: Record<RunStatus, string> = {
  done: '● done', running: '◐ running', queued: '○ waiting', failed: '✕ failed',
}

/** The landing page: what the system does, mapped to the course requirements, and which run to explore. */
export function Home() {
  const run = useRun()
  const { search } = useLocation()
  const problem = runProblem(run)
  const path = problem ? null : `/runs/${encodeURIComponent(run.diseaseId!)}/v/${run.version}`
  const { data, error, loading } = useApi<VersionDetail>(path)
  const ov = data?.overview

  const stepColumns: Column<Step>[] = [
    { key: 'step', label: 'Step', render: (s) => <span className="whitespace-nowrap font-semibold">{s.step}</span> },
    { key: 'requirement', label: 'Project requirement' },
    { key: 'system', label: 'In this system', render: (s) => s.system },
    { key: 'pages', label: 'Pages', render: (s) => (
      <ul>{s.pages.map((p) => (
        <li key={p.to} className="whitespace-nowrap">
          <Link to={{ pathname: p.to, search }} className="text-primary underline-offset-2 hover:underline">{p.label}</Link>
        </li>
      ))}</ul>
    ) },
  ]

  const versions = run.runs.flatMap((r) => [...r.versions].reverse())
  const runColumns: Column<VersionMeta>[] = [
    { key: 'disease', label: 'Disease', render: (m) => <>{m.disease_name} <span className="text-ink-muted">{m.disease_id}</span></> },
    { key: 'version', label: 'Version', num: true, render: (m) => `v${m.version}` },
    { key: 'status', label: 'Status', render: (m) => STATUS_WORD[m.status] ?? m.status },
    { key: 'trigger', label: 'Origin', render: (m) => versionOrigin(m) },
    { key: 'created', label: 'Created', render: (m) => m.created_at.slice(0, 10) },
    { key: 'auroc', label: 'Best AUROC', num: true, render: (m) => fmt(m.best_auroc, 2) },
    { key: 'open', label: '', render: (m) => {
      const current = m.disease_id === run.diseaseId && m.version === run.version
      return (
        <button type="button" disabled={current} onClick={() => run.setRun(m.disease_id, m.version)}
                className={cn('text-[0.78rem]', current ? 'font-semibold text-ink' : 'text-primary hover:underline')}>
          {current ? 'Selected' : 'Select'}
        </button>
      )
    } },
  ]

  return (
    <article>
      <PageHeader eyebrow="HOME" title="Disease mechanisms from a knowledge graph" />
      <div className="prose-serif max-w-[44rem]">
        <p>
          AlzGraph is a graph-based multi-agent system that proposes disease mechanisms worth testing,
          starting with Alzheimer disease. Agents collect what public databases know about the
          disease, the data is merged into one knowledge graph, graph algorithms rank genes and
          pathways that sit close to the known disease genes but are not yet linked to it, and a
          cited report explains the strongest candidates.
        </p>
        <p>
          The sidebar follows the same four steps from top to bottom. Table 1 shows how each step
          answers a requirement of Project 3.
        </p>
        <p>
          New here? <Link to={{ pathname: '/guide', search }} className="text-primary underline-offset-2 hover:underline">How to use AlzGraph</Link>{' '}
          explains how to study a new disease, explore a collected one, fetch more data and read
          the results.
        </p>
      </div>

      <div className="mt-6">
        <JournalTable number={1} caption="The system mapped to the project requirements."
                      columns={stepColumns} rows={STEPS} rowKey={(s) => s.step} />
      </div>

      <section className="mt-10" aria-labelledby="run-heading">
        <h2 id="run-heading" className="font-serif text-[1.35rem] font-semibold">
          {run.meta ? `${run.meta.disease_name}, version ${run.meta.version}` : 'Selected run'}
        </h2>
        {problem && <Notice tone={problem.tone} className="mt-3">{problem.text}</Notice>}
        {loading && <Notice className="mt-3">Loading the run overview…</Notice>}
        {error && <Notice tone="error" className="mt-3">The server could not load this run ({error}).</Notice>}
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
        <div className="flex flex-wrap items-center gap-3">
          <Link to={{ pathname: '/discover', search }}
                className="inline-flex h-9 items-center rounded-sm bg-primary px-4 text-[0.88rem] font-medium text-primary-foreground hover:opacity-90">
            Start a discovery →
          </Link>
          <Link to={{ pathname: '/graph', search }}
                className="text-[0.88rem] text-primary underline-offset-2 hover:underline">
            Explore the knowledge graph
          </Link>
        </div>
        <p className="mt-5 max-w-[44rem] text-[0.88rem] text-ink-muted">
          Interested in another disease?{' '}
          <Link to={{ pathname: '/discover', search }} state={{ focusSearch: true }}
                className="font-medium text-primary underline-offset-2 hover:underline">
            Explore another disease →
          </Link>{' '}
          Search Open Targets for any disease; a new one is collected by the four agents while you watch.
        </p>
      </section>

      {versions.length > 0 && (
        <section className="mt-10" aria-labelledby="runs-heading">
          <h2 id="runs-heading" className="mb-3 font-serif text-[1.35rem] font-semibold">Collected runs</h2>
          <JournalTable number={2} caption="Every collected version. Select one to explore it; the sidebar selector does the same."
                        columns={runColumns} rows={versions} rowKey={(m) => `${m.disease_id}|${m.version}`} />
        </section>
      )}

      <p className="caption mt-10 border-t border-rule pt-3 italic">{IN_SILICO_LINE}</p>
    </article>
  )
}
