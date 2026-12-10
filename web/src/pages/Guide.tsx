import type { ReactNode } from 'react'
import { Link } from 'react-router'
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

interface Step {
  step: string
  requirement: string
  system: ReactNode
  pages: string
}

/** Project 3's requirements, in the order of the workflow: collect, graph, discover, results. */
const STEPS: Step[] = [
  {
    step: 'Collect',
    requirement: 'Collect data with one agent per source',
    system: <>Four agents: <b>Open Targets</b> (disease–gene associations), <b>STRING</b>{' '}
      (protein–protein interactions), <b>Pathways</b> (Reactome and KEGG) and <b>PubMed</b>{' '}
      (literature co-mentions and evidence papers).</>,
    pages: 'Collected data: Open Targets, STRING, Pathways, PubMed',
  },
  {
    step: 'Graph',
    requirement: 'Merge the sources into one knowledge graph',
    system: <>Genes, pathways and the disease become nodes; interactions and pathway membership
      become edges. Strongly associated genes are marked as <i>seeds</i>.</>,
    pages: 'Knowledge graph',
  },
  {
    step: 'Discover',
    requirement: 'Rank candidates with graph algorithms',
    system: <>Genes and pathways near the seeds are ranked by <b>random walk with restart</b>,
      <b> shortest paths</b> and <b>Adamic-Adar link prediction</b>; agents turn the best
      candidates into hypotheses.</>,
    pages: 'Run a new discovery',
  },
  {
    step: 'Results',
    requirement: 'Evaluate, and report with citations',
    system: <>Each method is <b>evaluated by hiding known links</b>: some seed genes are hidden
      and we measure how well the method finds them again. A <b>cited report</b> explains the
      candidates; only papers a Critic agent accepted are cited.</>,
    pages: 'Reports, Ask the agents',
  },
]

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section className="mt-10" aria-labelledby={id}>
      <h2 id={id} className="font-serif text-[1.35rem] font-semibold">{title}</h2>
      <div className="prose-serif mt-2 max-w-[44rem] [&_li]:mt-1.5 [&_ol]:my-3 [&_ol]:list-decimal [&_ol]:pl-6 [&_ul]:my-3 [&_ul]:list-disc [&_ul]:pl-6">{children}</div>
    </section>
  )
}

/** About the project and a user guide: the two ways in (new disease, collected disease), fetch-more, versions and results. */
export function Guide() {
  const { data: schema, error } = useApi<SettingsSchema>('/settings/schema')
  const search = (
    <Link to="/" className="text-primary underline-offset-2 hover:underline">search on the first page</Link>
  )
  const stepColumns: Column<Step>[] = [
    { key: 'step', label: 'Step', render: (s) => <span className="whitespace-nowrap font-semibold">{s.step}</span> },
    { key: 'requirement', label: 'Project requirement' },
    { key: 'system', label: 'In this system', render: (s) => s.system },
    { key: 'pages', label: 'Where in the app' },
  ]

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
        <div className="text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">ABOUT & HOW TO USE</div>
        <h1 className="mt-1 font-serif text-[1.9rem] leading-tight font-semibold">How to use AlzGraph</h1>
      </header>

      <Section id="about" title="About AlzGraph">
        <p>
          AlzGraph is a graph-based multi-agent system that proposes disease mechanisms worth testing,
          starting with Alzheimer disease. Agents collect what public databases know about the
          disease, the data is merged into one knowledge graph, graph algorithms rank genes and
          pathways that sit close to the known disease genes but are not yet linked to it, and a
          cited report explains the strongest candidates.
        </p>
        <p>
          Table 1 shows how each step answers a requirement of Project 3. The rest of this page
          explains how to study a new disease, explore a collected one, fetch more data and read the
          results.
        </p>
        <p>
          <b>What you need:</b> only a web browser; there is nothing to install. On the public demo
          the server sleeps after an hour without visitors, so the first page may take 1–3 minutes
          to load.
        </p>
      </Section>

      <div className="mt-5 max-w-[56rem]">
        <JournalTable number={1} caption="The system mapped to the project requirements."
                      columns={stepColumns} rows={STEPS} rowKey={(s) => s.step} />
      </div>

      <Section id="new-disease" title="1. Study a new disease">
        <ol>
          <li>Use the {search} to look for the disease. The search uses Open Targets, so any
            disease it knows can be used (e.g. Parkinson disease, asthma).</li>
          <li>If the disease is already collected, open it and go on as in section 2. Otherwise
            start the collection. The four agents (Open Targets, STRING, Pathways, PubMed) then
            gather the data with the default settings of Table 2.</li>
          <li>Watch the progress: each agent shows ○ waiting, ◐ running, ● done or ✕ failed. A run
            usually takes 5–25 minutes. Only one runs at a time; others wait in a visible queue.
            You can leave the page and come back.</li>
          <li>When the four agents are done, the <b>Orchestrator</b> checks four data-sufficiency
            gates: enough seed genes, enough protein interactions, enough pathway coverage and
            enough literature. If one fails, it asks the matching agent for more data once, which
            creates a new version marked <i>Automatic (Orchestrator)</i>; its reason is shown in the
            run's progress.</li>
          <li>Then look at what each agent found on its page under <b>Collected data</b> in the
            disease's sidebar, and continue with the discovery (section 5).</li>
        </ol>
      </Section>

      <div className="mt-5 max-w-[56rem]">
        {error && <Notice tone="error">The default settings could not be loaded ({error}).</Notice>}
        {schema && (
          <JournalTable number={2} columns={settingColumns} rows={settingRows}
                        rowKey={(r) => r.setting}
                        caption="Default collection settings of a new disease, and the range a fetch-more may use." />
        )}
      </div>

      <Section id="collected-disease" title="2. Explore a disease that is already collected">
        <p>Alzheimer disease is preloaded, and the first page lists the diseases already studied.
          Open one to get its own sidebar; choose a data version there (<b>DATA VERSION</b>) and
          every page of the disease shows that version. To switch disease, go back with
          {' '}<b>← All diseases</b>.</p>
        <ol>
          <li><b>Reports</b>: the discoveries already made for the disease, such as Alzheimer's
            default report, with an overview of the selected version.</li>
          <li><b>Collected data</b>: one page per agent. Each explains what the agent does and
            shows its results as figures and tables: <b>Open Targets</b> (the disease genes and
            their scores), <b>STRING</b> (protein interactions), <b>Pathways</b> (Reactome and
            KEGG membership) and <b>PubMed</b> (literature co-mentions and evidence papers).</li>
          <li><b>Explore</b>: the disease's <b>Knowledge graph</b> page merges the four sources.
            Search a gene or pathway and click a node for its scores, pathways, shortest paths to
            the seed genes and papers. <b>Ask the agents</b> answers questions about the version
            (section 6).</li>
        </ol>
        <p>If an agent's data looks too thin, ask that agent for more (section 3).</p>
      </Section>

      <Section id="fetch-more" title="3. Not enough data? Fetch more">
        <p>At the bottom of each agent page, the <b>fetch-more</b> panel changes that agent's
          settings (Table 2 gives the allowed ranges). For example: lower the minimum association
          score to get more seed genes, add more STRING partners per seed, include KEGG, or keep
          more papers per gene. On the PubMed page you can also run a <b>targeted search</b> for
          one gene.</p>
        <p>A fetch-more does not re-download everything. The agent you changed and the steps
          after it run again; earlier data is reused (Table 3). A fetch-more counts as one of the
          day's collection runs.</p>
      </Section>

      <div className="mt-5 max-w-[56rem]">
        {schema && (
          <JournalTable number={3} columns={rerunColumns} rows={rerunRows} rowKey={(r) => r.agent}
                        caption="What a fetch-more on each page reruns, and what it reuses." />
        )}
      </div>

      <Section id="versions" title="4. Data versions">
        <p>A version belongs to the <b>disease</b>, not to one agent: each version is a complete,
          read-only set of the four agents' data, with its own graph, ranking and evaluation.
          Every collection or fetch-more creates the next version, built on the disease's latest
          finished version. So fetch-mores add up: asking STRING for more partners makes v3, and a
          PubMed fetch-more after it makes v4, which keeps v3's STRING data.</p>
        <p>The version list in the disease's sidebar says where each version came from:</p>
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
        <p>On a disease's page, press <b>Run a new discovery</b> in its sidebar. It uses the version
          chosen in the sidebar; for a disease that is not collected yet, the {search} starts the
          collection first. Then set a focus:</p>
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
          <li><b>Reports</b>: each discovery's report, like a short
            article: abstract, data, graph, evaluation, candidate genes and pathways, hypotheses,
            limitations and references. Superscript citations come only from cards the Critic
            accepted. Download it as Markdown or PDF.</li>
          <li><b>Evaluation</b>: known disease genes are hidden and the method must find them
            again. AUROC 0.5 means no better than random; the baselines (degree, pathway size,
            enrichment) show what a simple rule achieves.</li>
          <li><b>Ask the agents</b>: ask about the genes, pathways and papers of the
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
