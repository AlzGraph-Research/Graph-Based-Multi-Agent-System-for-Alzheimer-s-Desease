import { useState, type ReactNode } from 'react'
import { useParams } from 'react-router'
import { AGENTS, type AgentName, type AgentPage as AgentPageData } from '@/api/types'
import { useApi } from '@/api/useApi'
import { FetchMorePanel } from '@/components/FetchMorePanel'
import { Notice } from '@/components/Notice'
import { PageHeader } from '@/components/PageHeader'
import { StatRow } from '@/components/StatRow'
import { IN_SILICO_LINE } from '@/lib/format'
import { useRun } from '@/state/run'
import { runProblem } from '@/state/runStatus'
import { AgentFindings } from './agentFindings'

interface AgentInfo {
  title: string
  intro: (disease: string) => ReactNode
}

/** What each collection agent does and which database it queries, in plain words. */
const INFO: Record<AgentName, AgentInfo> = {
  opentargets: {
    title: 'Open Targets',
    intro: (d) => <>
      The Open Targets agent asks the <b>Open Targets Platform</b> for every gene associated with {d},
      each with a disease–gene association score between 0 and 1 that combines genetic, literature,
      animal-model and other evidence. Genes at or above the seed threshold become the <i>seed
      genes</i>: the known disease genes the rest of the system starts from.
    </>,
  },
  string: {
    title: 'STRING',
    intro: () => <>
      The STRING agent places the seed genes on the <b>STRING</b> database of protein–protein
      interactions and adds their interaction partners. These interactions are the edges of the
      knowledge graph that the ranking algorithms walk along.
    </>,
  },
  pathways: {
    title: 'Pathways (Reactome + KEGG)',
    intro: () => <>
      The Pathways agent looks up the <b>Reactome</b> pathways and, when the version includes them,
      the <b>KEGG</b> pathways that each gene in the network belongs to (KEGG’s Human Diseases maps
      are left out of the ranking). Pathway membership links genes to biological processes, so
      whole pathways can be ranked by how close they sit to the seed genes.
    </>,
  },
  pubmed: {
    title: 'PubMed',
    intro: (d) => <>
      The PubMed agent counts how many <b>PubMed</b> papers mention each gene together with {d}{' '}
      (literature co-mentions), and keeps the most relevant papers for the top-ranked candidate
      genes as evidence that the other agents read when they write hypotheses.
    </>,
  },
}

const isAgent = (a: string | undefined): a is AgentName => AGENTS.includes(a as AgentName)

/** One collection agent: what it does, what it collected (figures, chart or network, table). */
export function AgentPage() {
  const { agent } = useParams()
  const run = useRun()
  const known = isAgent(agent)
  const problem = known ? runProblem(run, agent) : null
  const path = known && !problem
    ? `/runs/${encodeURIComponent(run.diseaseId!)}/v/${run.version}/agents/${agent}` : null
  const [reload, setReload] = useState(0)
  const { data, error, loading } = useApi<AgentPageData>(path, { reload })

  if (!known) {
    return (
      <article>
        <PageHeader eyebrow="COLLECTED DATA" title="Unknown agent" />
        <Notice>There is no collection agent called “{agent}”. Choose one in the sidebar.</Notice>
      </article>
    )
  }

  const info = INFO[agent]
  return (
    <article>
      <PageHeader eyebrow="COLLECTED DATA" title={info.title} />
      <section aria-labelledby="what" className="max-w-[44rem]">
        <h2 id="what" className="mb-1 text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted uppercase">
          What this agent does
        </h2>
        <p className="prose-serif">{info.intro(run.meta?.disease_name ?? 'the disease')}</p>
      </section>

      {problem && <Notice tone={problem.tone} className="mt-6">{problem.text}</Notice>}
      {loading && !data && <Notice className="mt-6">Loading what the agent collected…</Notice>}
      {error && (
        <Notice tone="error" className="mt-6">
          The server could not load this agent’s data ({error}).
        </Notice>
      )}
      {data && (
        <>
          <StatRow items={data.summary.map((s) => ({ ...s, label: prettyLabel(s.label) }))} />
          <AgentFindings agent={agent} page={data} />
        </>
      )}
      <FetchMorePanel agent={agent} onChanged={() => setReload((n) => n + 1)} />
      <p className="caption mt-10 border-t border-rule pt-3 italic">{IN_SILICO_LINE}</p>
    </article>
  )
}

/** Source names inside summary labels, e.g. "Pathways (reactome)" -> "Pathways (Reactome)". */
function prettyLabel(label: string): string {
  return label.replace(/\breactome\b/g, 'Reactome').replace(/\bkegg\b/g, 'KEGG')
}
