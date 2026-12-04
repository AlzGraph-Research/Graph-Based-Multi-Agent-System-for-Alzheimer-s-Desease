// The figure and table of each collection agent's page.
import type {
  AgentName, AgentPage, OpenTargetsRow, Paper, PathwayListRow, PubmedRow, StringRow,
} from '@/api/types'
import { BarPlot, HBarPlot, HistogramPlot } from '@/components/charts'
import { CytoGraph } from '@/components/CytoGraph'
import { ExternalLink } from '@/components/ExternalLink'
import { Figure } from '@/components/Figure'
import { GraphLegend } from '@/components/GraphLegend'
import { JournalTable, type Column } from '@/components/JournalTable'
import { fmt, isReactome, pubmedUrl, reactomeUrl } from '@/lib/format'

const TABLE_ROWS = 50
const RETRIEVED_LABEL = 'retrieved literature (not reviewed by the Critic)'

export function AgentFindings({ agent, page }: { agent: AgentName; page: AgentPage }) {
  switch (agent) {
    case 'opentargets': return <OpenTargets page={page as AgentPage<'opentargets'>} />
    case 'string': return <StringNet page={page as AgentPage<'string'>} />
    case 'pathways': return <Pathways page={page as AgentPage<'pathways'>} />
    case 'pubmed': return <PubMed page={page as AgentPage<'pubmed'>} />
  }
}

const rank = <T,>(): Column<T> => ({ key: '#', label: '#', num: true, render: (_r, i) => i + 1 })
const gene = <T extends { gene: string }>(): Column<T> =>
  ({ key: 'gene', label: 'Gene', render: (r) => <b className="font-semibold">{r.gene}</b> })

function summaryValue(page: AgentPage, label: string): number | undefined {
  const v = page.summary.find((s) => s.label === label)?.value
  return typeof v === 'number' ? v : undefined
}

// ---- Open Targets ----------------------------------------------------------------------------

/** The strongest evidence types behind an association, e.g. "europepmc, clinical precedence". */
function topSources(scores: OpenTargetsRow['datasource_scores'], n = 3): string {
  return Object.entries(scores)
    .filter((e): e is [string, number] => typeof e[1] === 'number')
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, n)
    .map(([k]) => k.replaceAll('_', ' '))
    .join(', ')
}

function OpenTargets({ page }: { page: AgentPage<'opentargets'> }) {
  const threshold = summaryValue(page, 'Seed threshold')
  const columns: Column<OpenTargetsRow>[] = [
    rank(), gene(),
    { key: 'name', label: 'Name', render: (r) => r.name ?? '–' },
    { key: 'score', label: 'Score', num: true, render: (r) => r.score.toFixed(3) },
    { key: 'sources', label: 'Strongest evidence', render: (r) =>
      <span className="text-ink-muted">{topSources(r.datasource_scores)}</span> },
  ]
  return (
    <>
      {page.chart?.type === 'histogram' && (
        <Figure number={1} caption={<>
          Distribution of disease–gene association scores over all retrieved genes (symmetric-log
          count axis).{threshold !== undefined && <> Bins at or above the seed threshold ({threshold})
          are shown in blue.</>}
        </>}>
          <HistogramPlot chart={page.chart} highlightFrom={threshold}
                         xLabel="Association score" yLabel="Genes" />
        </Figure>
      )}
      <JournalTable number={1} columns={columns} rows={page.table} rowKey={(r) => r.gene}
                    caption={`The ${page.table.length} strongest disease–gene associations, by overall score.`} />
    </>
  )
}

// ---- STRING ----------------------------------------------------------------------------------

function StringNet({ page }: { page: AgentPage<'string'> }) {
  const graph = page.graph
  const seeds = graph?.nodes.filter((n) => n.data.kind === 'seed').length ?? 0
  const partners = (graph?.nodes.length ?? 0) - seeds
  // Legend only for the kinds drawn (partners can be novel candidates or other genes).
  const kinds = (['seed', 'novel', 'gene'] as const).filter((k) => graph?.nodes.some((n) => n.data.kind === k))
  const columns: Column<StringRow>[] = [
    rank(), gene(),
    { key: 'degree', label: 'Interactions', num: true, render: (r) => fmt(r.degree) },
    { key: 'role', label: 'Role', render: (r) => r.is_seed ? 'Seed gene' : 'Interaction partner' },
  ]
  return (
    <>
      {graph && (
        <Figure number={1} caption={<>
          The {seeds} most connected seed genes
          {partners > 0 && ` and ${partners} of their interaction partners`} in the STRING network,
          with the {fmt(graph.edges.length)} interactions among them. Drag to pan or move nodes.
        </>}>
          <div className="mb-2"><GraphLegend kinds={kinds} /></div>
          <CytoGraph elements={graph} height={440} zoom={false}
                     label="STRING protein–protein interaction network around the seed genes" />
        </Figure>
      )}
      <JournalTable number={1} columns={columns} rows={page.table} rowKey={(r) => r.gene}
                    caption={`The ${page.table.length} most connected genes in the interaction network.`} />
    </>
  )
}

// ---- Pathways --------------------------------------------------------------------------------

function Pathways({ page }: { page: AgentPage<'pathways'> }) {
  const largest = page.table.slice(0, 12).map((r) => ({ label: r.name, value: r.size }))
  const columns: Column<PathwayListRow>[] = [
    rank(),
    { key: 'pathway_id', label: 'ID', render: (r) => isReactome(r.pathway_id)
      ? <ExternalLink href={reactomeUrl(r.pathway_id)} className="whitespace-nowrap">{r.pathway_id}</ExternalLink>
      : <span className="whitespace-nowrap">{r.pathway_id}</span> },
    { key: 'name', label: 'Pathway' },
    { key: 'size', label: 'Genes in network', num: true, render: (r) => fmt(r.size) },
    { key: 'source', label: 'Source', render: (r) => r.source === 'kegg' ? 'KEGG' : 'Reactome' },
  ]
  return (
    <>
      {largest.length > 0 && (
        <Figure number={1} caption="The largest pathways, by the number of network genes they contain.">
          <HBarPlot data={largest} valueName="Genes" />
        </Figure>
      )}
      <JournalTable number={1} columns={columns} rows={page.table} rowKey={(r) => r.pathway_id}
                    caption={`The ${page.table.length} largest pathways. IDs link to the source database.`} />
    </>
  )
}

// ---- PubMed ----------------------------------------------------------------------------------

function PubMed({ page }: { page: AgentPage<'pubmed'> }) {
  const rows = page.table.slice(0, TABLE_ROWS)
  const columns: Column<PubmedRow>[] = [
    rank(), gene(),
    { key: 'co', label: 'Papers with the disease', num: true, render: (r) => fmt(r.n_cooccurrence) },
    { key: 'total', label: 'Papers on the gene', num: true, render: (r) => fmt(r.n_gene_total) },
    { key: 'share', label: 'Share', num: true, render: (r) =>
      r.n_cooccurrence && r.n_gene_total ? `${(100 * r.n_cooccurrence / r.n_gene_total).toFixed(1)}%` : '–' },
  ]
  return (
    <>
      {page.chart?.type === 'bar' && (
        <Figure number={1} caption={`Literature co-mentions: PubMed papers that mention both the gene and the disease, for the ${page.chart.series.length} most co-mentioned genes.`}>
          <BarPlot chart={page.chart} yLabel="Papers" valueName="Papers" />
        </Figure>
      )}
      <JournalTable number={1} columns={columns} rows={rows} rowKey={(r) => r.gene}
                    caption={`Co-mention counts for the ${rows.length} most co-mentioned of ${fmt(page.table.length)} genes.`} />
      {page.papers && page.papers.length > 0 && <EvidencePapers papers={page.papers} />}
    </>
  )
}

function EvidencePapers({ papers }: { papers: Paper[] }) {
  const byGene = new Map<string, Paper[]>()
  for (const p of papers) {
    const g = p.gene ?? '–'
    byGene.set(g, [...(byGene.get(g) ?? []), p])
  }
  return (
    <section className="mt-10" aria-labelledby="evidence">
      <h2 id="evidence" className="font-serif text-[1.25rem] font-semibold">Evidence papers</h2>
      <p className="caption mt-0 mb-3">
        {papers.length} papers for {byGene.size} candidate genes — {RETRIEVED_LABEL}.
      </p>
      <dl className="space-y-3 text-[0.84rem]">
        {[...byGene].map(([g, ps]) => (
          <div key={g} className="grid grid-cols-[5.5rem_1fr] gap-x-3">
            <dt className="font-semibold">{g}</dt>
            <dd>
              <ul className="space-y-1">
                {ps.map((p, i) => (
                  <li key={p.pmid ?? i} className="leading-snug">
                    {p.pmid ? <ExternalLink href={pubmedUrl(p.pmid)}>{p.title ?? `PMID ${p.pmid}`}</ExternalLink>
                            : p.title}
                    <span className="text-ink-muted"> {[p.journal, p.year].filter(Boolean).join(', ')}</span>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
