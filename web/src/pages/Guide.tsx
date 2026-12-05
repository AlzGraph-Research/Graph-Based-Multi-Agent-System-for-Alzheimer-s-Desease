import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { AGENTS, type AgentName, type SettingsSchema } from '@/api/types'
import { useApi } from '@/api/useApi'
import { JournalTable, type Column } from '@/components/JournalTable'
import { Notice } from '@/components/Notice'
import { GENE_METHOD_NAMES, IN_SILICO_LINE, SETTING_LABEL, settingValue } from '@/lib/format'

const AGENT_NAME: Record<AgentName, string> = {
  opentargets: 'Open Targets', string: 'STRING', pathways: 'Pathways', pubmed: 'PubMed',
}

/** Readable names of the pipeline steps a fetch-more can rerun. */
const STEP_NAME: Record<string, string> = {
  opentargets: 'Open Targets', string: 'STRING', pathways: 'Pathways', pubmed: 'PubMed counts',
  graph: 'graph', ranking: 'ranking', evaluation: 'evaluation', evidence: 'evidence papers',
  snapshot: 'snapshot',
}

const SETTING_MEANING: Record<string, string> = {
  seed_min_score: 'Genes at or above this Open Targets score become seed genes (the known disease genes).',
  max_seeds: 'At most this many seed genes, the highest-scoring first.',
  partners_per_seed: 'How many STRING interaction partners are added around each seed gene.',
  string_min_score: 'Only STRING interactions at or above this confidence (out of 1000) are kept.',
  include_kegg: 'Add KEGG pathways next to the Reactome pathways.',
  refresh: 'Fetch the Reactome and KEGG data again instead of using the cached copy.',
  papers_per_gene: 'How many PubMed papers are kept as evidence for each top candidate gene.',
}

interface SettingRow { agent: AgentName; setting: string }
interface RerunRow { agent: AgentName; settings: string[]; reruns: string[] }

function range(schema: SettingsSchema, s: string): string {
  const r = schema.ranges[s]
  if (r) return `${r.min}–${r.max}`
  return s === 'include_kegg' ? 'yes or no' : s === 'refresh' ? 'on request' : '–'
}

/** The data a fetch-more on `agent`'s page keeps from the version it builds on. */
function reused(agent: AgentName, reruns: string[]): string {
  if (agent === 'opentargets') return 'Open Targets data (seeds are picked again from it with the new settings)'
  if (agent === 'pubmed') return 'Open Targets, STRING, Pathways, the PubMed counts, the graph and its ranking'
  const kept = AGENTS.filter((a) => !reruns.includes(a)).map((a) => AGENT_NAME[a])
  return kept.length ? kept.join(', ') : 'nothing'
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section className="mt-10" aria-labelledby={id}>
      <h2 id={id} className="font-serif text-[1.35rem] font-semibold">{title}</h2>
      <div className="prose-serif mt-2 max-w-[44rem] [&_li]:mt-1.5 [&_ol]:my-3 [&_ol]:list-decimal [&_ol]:pl-6 [&_ul]:my-3 [&_ul]:list-disc [&_ul]:pl-6">{children}</div>
    </section>
  )
}

/** A user guide: the two ways in (new disease, collected disease), fetch-more, versions and results. */
export function Guide() {
  const { search } = useLocation()
  const { data: schema, error } = useApi<SettingsSchema>('/settings/schema')
  const to = (pathname: string, label: string) => (
    <Link to={{ pathname, search }} className="text-primary underline-offset-2 hover:underline">{label}</Link>
  )

  const settingRows: SettingRow[] = schema
    ? AGENTS.flatMap((agent) => [...schema.fetch_more[agent]].sort()
        .filter((s) => s in schema.defaults).map((setting) => ({ agent, setting })))
    : []
  const settingColumns: Column<SettingRow>[] = [
    { key: 'agent', label: 'Agent', render: (r, i) =>
        i === 0 || settingRows[i - 1].agent !== r.agent ? <b>{AGENT_NAME[r.agent]}</b> : null },
    { key: 'setting', label: 'Setting', render: (r) => SETTING_LABEL[r.setting] ?? r.setting },
    { key: 'default', label: 'Default', num: true, render: (r) => settingValue(schema!.defaults[r.setting]) },
    { key: 'range', label: 'Fetch-more range', num: true, render: (r) => range(schema!, r.setting) },
    { key: 'meaning', label: 'What it does', render: (r) => SETTING_MEANING[r.setting] ?? '' },
  ]

  const rerunRows: RerunRow[] = schema
    ? AGENTS.map((agent) => ({ agent, settings: schema.fetch_more[agent], reruns: schema.reruns[agent] }))
    : []
  const rerunColumns: Column<RerunRow>[] = [
    { key: 'agent', label: 'Page', render: (r) => <b>{AGENT_NAME[r.agent]}</b> },
    { key: 'settings', label: 'You can change', render: (r) =>
        r.settings.map((s) => SETTING_LABEL[s] ?? s).join(', ') },
    { key: 'reruns', label: 'Runs again', render: (r) => r.reruns.map((s) => STEP_NAME[s] ?? s).join(' → ') },
    { key: 'reused', label: 'Reused from the previous version', render: (r) => reused(r.agent, r.reruns) },
  ]

  return (
    <article>
      <header className="mb-5">
        <div className="text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">GUIDE</div>
        <h1 className="mt-1 font-serif text-[1.9rem] leading-tight font-semibold">How to use AlzGraph</h1>
      </header>

      <div className="prose-serif max-w-[44rem]">
        <p>
          AlzGraph looks for new pathways of a disease in four steps, the four groups of the
          sidebar: <b>collect</b> the data, merge it into a <b>graph</b>, <b>discover</b> candidate
          genes and pathways, and read the <b>results</b>. This page explains how to go through them,
          whether you start from a new disease or from one that is already collected.
        </p>
        <p>
          <b>What you need:</b> only a web browser; there is nothing to install. On the public demo
          the server sleeps after an hour without visitors, so the first page may take 1–3 minutes
          to load.
        </p>
      </div>

      <Section id="new-disease" title="1. Study a new disease">
        <ol>
          <li>Open {to('/discover', 'New pathways')} and search for the disease. The search uses
            Open Targets, so any disease it knows can be used (e.g. Parkinson disease, asthma).</li>
          <li>If the disease is marked <i>ready</i>, someone already collected it: go on as in
            section 2. Otherwise start the collection. The four agents (Open Targets, STRING,
            Pathways, PubMed) then gather the data with the default settings of Table 1.</li>
          <li>Watch the progress: each agent shows ○ waiting, ◐ running, ● done or ✕ failed. A run
            usually takes 5–25 minutes. Only one runs at a time; others wait in a visible queue.
            You can leave the page and come back.</li>
          <li>When the four agents are done, the <b>Orchestrator</b> checks four data-sufficiency
            gates: enough seed genes, enough protein interactions, enough pathway coverage and
            enough literature. If one fails, it asks the matching agent for more data once, which
            creates a new version marked <i>Automatic (Orchestrator)</i>; its reason is shown in the
            run's progress.</li>
          <li>Then look at what each agent found on its page in <b>1 · COLLECT</b>, and continue
            with the discovery (section 5).</li>
        </ol>
      </Section>

      <div className="mt-5 max-w-[56rem]">
        {error && <Notice tone="error">The default settings could not be loaded ({error}).</Notice>}
        {schema && (
          <JournalTable number={1} columns={settingColumns} rows={settingRows}
                        rowKey={(r) => r.setting}
                        caption="Default collection settings of a new disease, and the range a fetch-more may use." />
        )}
      </div>

      <Section id="collected-disease" title="2. Explore a disease that is already collected">
        <p>Alzheimer disease is preloaded. Choose a disease and a data version in the sidebar
          (<b>DISEASE</b> and <b>DATA VERSION</b>); every page then shows that version.</p>
        <ol>
          <li><b>1 · COLLECT</b>: one page per agent. Each explains what the agent does and shows
            its results as figures and tables: {to('/collect/opentargets', 'Open Targets')} (the
            disease genes and their scores), {to('/collect/string', 'STRING')} (protein
            interactions), {to('/collect/pathways', 'Pathways')} (Reactome and KEGG membership)
            and {to('/collect/pubmed', 'PubMed')} (literature co-mentions and evidence papers).</li>
          <li><b>2 · GRAPH</b>: the {to('/graph', 'Knowledge graph')} merges the four sources.
            Search a gene or pathway and click a node for its scores, pathways, shortest paths to
            the seed genes and papers.</li>
          <li><b>3 · DISCOVER</b> and <b>4 · RESULTS</b>: see sections 5 and 6. Earlier
            discoveries of the disease, such as Alzheimer's default report, are listed under
            {' '}{to('/reports', 'Reports & evaluation')}.</li>
        </ol>
        <p>If an agent's data looks too thin, ask that agent for more (section 3).</p>
      </Section>

      <Section id="fetch-more" title="3. Not enough data? Fetch more">
        <p>At the bottom of each agent page, the <b>fetch-more</b> panel changes that agent's
          settings (Table 1 gives the allowed ranges). For example: lower the minimum association
          score to get more seed genes, add more STRING partners per seed, include KEGG, or keep
          more papers per gene. On the PubMed page you can also run a <b>targeted search</b> for
          one gene.</p>
        <p>A fetch-more does not re-download everything. The agent you changed and the steps
          after it run again; earlier data is reused (Table 2). A fetch-more counts as one of the
          day's collection runs.</p>
      </Section>

      <div className="mt-5 max-w-[56rem]">
        {schema && (
          <JournalTable number={2} columns={rerunColumns} rows={rerunRows} rowKey={(r) => r.agent}
                        caption="What a fetch-more on each page reruns, and what it reuses." />
        )}
      </div>

      <Section id="versions" title="4. Data versions">
        <p>A version belongs to the <b>disease</b>, not to one agent: each version is a complete,
          read-only set of the four agents' data, with its own graph, ranking and evaluation.
          Every collection or fetch-more creates the next version, built on the disease's latest
          finished version. So fetch-mores add up: asking STRING for more partners makes v3, and a
          PubMed fetch-more after it makes v4, which keeps v3's STRING data.</p>
        <p>The version list in the sidebar says where each version came from:</p>
        <ul>
          <li><b>Initial</b>: the first collection of a new disease.</li>
          <li><b>Fetch more</b>: a user asked an agent for more data.</li>
          <li><b>Automatic (Orchestrator)</b>: a data-sufficiency gate failed and the Orchestrator
            fetched more.</li>
          <li><b>Bundled snapshot</b> and <b>Startup KEGG collection</b>: Alzheimer's v1 comes
            from the project's public data release, which leaves KEGG out for licence reasons;
            v2 is collected when the server starts, with KEGG.</li>
        </ul>
        <p>The newest finished version is the default. Every report has a table comparing the
          disease's versions: what changed and how the numbers moved.</p>
      </Section>

      <Section id="discover" title="5. Run a discovery">
        <p>Open {to('/discover', 'New pathways')}, choose the disease and version, then set a focus:</p>
        <ul>
          <li><b>Mechanism keywords</b> (optional): only genes in pathways whose names match are
            ranked, e.g. <i>inflammation</i>, <i>mitochondria</i>, <i>synapse</i>.</li>
          <li><b>Ranking method</b>: {Object.values(GENE_METHOD_NAMES).join(', ')}; by default the
            method that did best in the evaluation.</li>
          <li><b>Exclude hub genes</b>: hubs interact with very many proteins and can rank high for
            that reason alone.</li>
          <li><b>Candidates</b> (1–25) and <b>hypothesis cards</b> (0–5).</li>
        </ul>
        <p>Then run the agents and watch them work (about 1–2 minutes). Two quality gates check
          the candidates; if one fails, the Orchestrator re-ranks, excludes hubs, fetches more
          literature or adds a caveat. The Hypothesis agent writes a card per top candidate, and
          the Critic agent checks every claim against the papers it cites.</p>
      </Section>

      <Section id="results" title="6. Read the results">
        <ul>
          <li><b>{to('/reports', 'Reports & evaluation')}</b>: each discovery's report, like a short
            article: abstract, data, graph, evaluation, candidate genes and pathways, hypotheses,
            limitations and references. Superscript citations come only from cards the Critic
            accepted. Download it as Markdown or PDF.</li>
          <li><b>Evaluation</b>: known disease genes are hidden and the method must find them
            again. AUROC 0.5 means no better than random; the baselines (degree, pathway size,
            enrichment) show what a simple rule achieves.</li>
          <li><b>{to('/ask', 'Ask the agents')}</b>: ask about the genes, pathways and papers of the
            selected version; the answer cites its sources.</li>
        </ul>
        <p><b>Daily limits on the public demo:</b> 3 collection runs (new disease or fetch-more),
          20 questions, discoveries and targeted searches for all visitors together, and 5 of
          those per browser session. The daily limits reset at 00:00 UTC.</p>
        <p className="text-[0.85rem] italic text-ink-muted">{IN_SILICO_LINE}</p>
      </Section>
    </article>
  )
}
