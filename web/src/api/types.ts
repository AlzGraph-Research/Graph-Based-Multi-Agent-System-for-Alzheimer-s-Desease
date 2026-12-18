// TypeScript mirrors of the JSON the FastAPI backend (src/alzgraph/api) returns.
// Non-finite floats are serialised as null by the backend.

// ---- runs (store.py) ------------------------------------------------------------------

export const AGENTS = ['opentargets', 'string', 'pathways', 'pubmed'] as const
export type AgentName = (typeof AGENTS)[number]

export type RunStatus = 'queued' | 'running' | 'done' | 'failed'
export type Trigger = 'seed' | 'user' | 'fetch_more' | 'auto'

/** store.VersionMeta.to_dict() */
export interface VersionMeta {
  disease_id: string
  disease_name: string
  version: number
  status: RunStatus
  agents: Partial<Record<AgentName, RunStatus>>
  settings: Record<string, unknown>
  parent: number | null
  changed: Record<string, [unknown, unknown]>
  trigger: Trigger
  created_at: string
  finished_at: string | null
  counts: Record<string, number> | null
  best_auroc: number | null
  error: string | null
  /** the data-sufficiency gates of the finished collection, [] before they ran */
  gates: GateResult[]
}

/** One data-sufficiency gate result (pipeline/gates.py GateReport.to_dict());
 *  `metrics.suggest` names the agent that could add more data. */
export interface GateResult {
  name: string
  passed: boolean
  metrics: Record<string, unknown>
  flagged: string[]
  message: string
}

/** One entry of GET /api/runs */
export interface RunSummary {
  disease_id: string
  disease_name: string
  default_version: number | null
  versions: VersionMeta[]
}

// ---- collection (routes_collect.py, pipeline/collect.py) -------------------------------

/** One hit of GET /api/diseases/search?q= */
export interface DiseaseHit {
  id: string
  name: string
  description: string
}

/** One entry of GET /api/queue; pending versions are numbered from 1, the running one is 0. */
export interface QueueRow {
  disease_id: string
  version: number
  position: number
  status: RunStatus
}

export const STAGES = ['graph', 'ranking', 'evaluation', 'evidence', 'snapshot'] as const
export type StageName = (typeof STAGES)[number]

export interface AgentEvent {
  seq: number
  type: 'agent'
  agent: AgentName
  status: RunStatus
  message: string
  counts: Record<string, number | null>
}

export interface StageEvent {
  seq: number
  type: 'stage'
  stage: StageName
  status: 'running' | 'done' | 'failed'
  message: string
}

/** A data-sufficiency gate result, as it is reported during the run. */
export interface GateEvent extends GateResult {
  seq: number
  type: 'gate'
}

export interface RunFinishedEvent {
  seq: number
  type: 'finished'
  status: RunStatus
  error: string | null
}

/** The Orchestrator's decision after a done collection with a failing gate
 *  (pipeline/collect.py _auto_round). `accepted` false: not applied, `reason` says why;
 *  without `action` the model could not decide at all. */
export interface DecisionEvent {
  seq: number
  type: 'decision'
  action?: 'accept' | 'fetch_more'
  agent?: AgentName | null
  /** setting -> the new value the Orchestrator asked for */
  params?: Record<string, number | boolean>
  reason: string
  accepted: boolean
}

/** Why no automatic round ran, or a step of it that could not be done. */
export interface NoteEvent {
  seq: number
  type: 'note'
  message: string
}

/** The automatic fetch-more version (trigger "auto") the Orchestrator started. */
export interface ChildEvent {
  seq: number
  type: 'child'
  version: number
}

/** GET /api/runs/{did}/v/{n}/events (a stream) and .../trace (one JSON list) */
export type CollectEvent = AgentEvent | StageEvent | GateEvent | DecisionEvent | NoteEvent |
  ChildEvent | RunFinishedEvent

/** GET /api/settings/schema: what each agent's fetch-more form may change. */
export interface SettingsSchema {
  /** agent -> the settings it may change ("refresh" re-fetches the pathway data) */
  fetch_more: Record<AgentName, string[]>
  ranges: Record<string, { min: number; max: number; type: 'int' | 'float' }>
  defaults: Record<string, number | boolean>
  /** agent -> the steps its fetch-more reruns, in pipeline order */
  reruns: Record<AgentName, string[]>
}

/** POST /api/runs/{did}/fetch-more with `gene`: papers added, or an /api/ask-style refusal. */
export type TargetedSearchReply = { added: number } | { status: string; message: string; result: null }

/** GET /api/runs/{did} */
export interface RunVersions {
  default_version: number | null
  versions: VersionMeta[]
}

/** queries.overview(), included in GET /api/runs/{did}/v/{n} when the version is done */
export interface Overview {
  disease_id: string
  disease_name: string
  retrieved_at: string
  best_gene: string
  best_pw: string
  counts: {
    genes: number
    seeds: number
    novel: number
    pathways: number
    ppi_edges: number
    genes_with_papers: number
    papers: number
  }
}

/** GET /api/runs/{did}/v/{n} */
export interface VersionDetail extends VersionMeta {
  overview?: Overview
}

// ---- graph (serialize.cytoscape) -------------------------------------------------------

export type NodeKind = 'seed' | 'novel' | 'gene' | 'pathway' | 'disease'

export interface CyNode {
  data: { id: string; label: string; kind: NodeKind }
}

export interface CyEdge {
  data: { id: string; source: string; target: string; kind: string; weight: number | null }
}

/** serialize.cytoscape(); GET /api/runs/{did}/v/{n}/graph */
export interface Cytoscape {
  nodes: CyNode[]
  edges: CyEdge[]
}

// ---- agent pages (serialize.agent_page) -------------------------------------------------

export interface SummaryItem {
  label: string
  value: string | number | null
}

export interface HistogramChart {
  type: 'histogram'
  series: { bin_start: number; bin_end: number; count: number }[]
}

export interface BarChart {
  type: 'bar'
  series: { label: string; value: number }[]
}

export interface Paper {
  gene?: string
  pmid: string | null
  title: string | null
  journal: string | null
  year: number | string | null
  abstract?: string | null
}

/** serialize._opentargets table row (top 50 by score). */
export interface OpenTargetsRow {
  gene: string
  name: string | null
  score: number
  datasource_scores: Record<string, number | null>
}

/** serialize._string table row (top 50 by degree in the PPI graph). */
export interface StringRow {
  gene: string
  degree: number
  is_seed: boolean
}

/** serialize._pathways table row (top 50 by member count). */
export interface PathwayListRow {
  pathway_id: string
  name: string
  size: number
  source: string // "reactome" | "kegg"
}

/** serialize._pubmed table row (every gene, by co-mentions). */
export interface PubmedRow {
  gene: string
  n_cooccurrence: number | null
  n_gene_total: number | null
}

export interface AgentRows {
  opentargets: OpenTargetsRow
  string: StringRow
  pathways: PathwayListRow
  pubmed: PubmedRow
}

/** GET /api/runs/{did}/v/{n}/agents/{agent}; `table` rows differ per agent. */
export interface AgentPage<A extends AgentName = AgentName> {
  summary: SummaryItem[]
  table: AgentRows[A][]
  chart: HistogramChart | BarChart | null // opentargets: histogram, pubmed: bar
  graph?: Cytoscape // string
  papers?: Paper[] // pubmed
}

// ---- gene / pathway tables (app/queries.py) ---------------------------------------------

export interface GeneRow {
  rank: number
  gene: string
  score: number
  degree: number
  hub: boolean
  n_cooccurrence: number | null
  n_papers: number
  pathways: string
}

export interface GeneTable {
  rows: GeneRow[]
  matched_pathways: { id: string; name: string }[]
  empty_reason: string | null
}

export interface GeneDetail {
  gene: string
  name: string | null
  gene_id: string | null
  is_seed: boolean
  degree: number
  hub: boolean
  scores: Record<string, { score: number | null; rank: number | null }>
  pathways: { id: string; name: string }[]
  seed_paths: string[][] // shortest PPI paths to the nearest seeds, gene first
  papers: Paper[]
}

export interface PathwayRow {
  rank: number
  pathway_id: string
  name: string
  score: number
  size: number
  n_seeds: number
  n_novel: number
  p_value: number
  q_value: number
}

export interface PathwayTable {
  rows: PathwayRow[]
  empty_reason: string | null
}

export interface PathwayDetail {
  id: string
  name: string
  size: number
  seeds: string[]
  p_value: number
  q_value: number
  novel: { gene: string; score: number; rank: number }[]
  scores: Record<string, number>
}

export interface EvaluationRow {
  method: string
  auroc: number | null
  auroc_std: number | null
  n: number | null
  recall20?: number | null
  recall20_std?: number | null
  prec10?: number | null
  prec10_std?: number | null
}

/** GET /api/runs/{did}/v/{n}/evaluation */
export interface Evaluation {
  genes: EvaluationRow[]
  pathways: EvaluationRow[]
  info: Record<string, unknown> | null
}

// ---- agents: cards and traces (agents/schemas.py, agents/findings.py) --------------------

export interface Claim {
  text: string
  citations: string[]
}

export interface HypothesisCard {
  gene: string
  chain: string[]
  rationale: string
  graph_evidence: string[]
  claims: Claim[]
  uncertainty: string
}

export interface TraceEvent {
  step: string
  kind: string
  detail: Record<string, unknown>
  ms: number
}

/** findings.result_to_dict() */
export interface AgentResult {
  answer: string
  language: string
  cards: HypothesisCard[]
  cited_pmids: string[]
  stopped_by_budget: boolean
  error: string | null
  trace: TraceEvent[]
}

// ---- ask (routes_ask.py) -----------------------------------------------------------------

export interface AskBody {
  disease_id: string
  version: number
  question: string
}

/** POST /api/ask */
export interface AskReply {
  status: string // "ok" | "invalid" | "unconfigured" | limit reasons
  message: string | null
  result: AgentResult | null
}

/** GET /api/limits */
export interface Limits {
  session_remaining: number
  questions_remaining: number
  runs_remaining: number
}

// ---- discovery (discovery/schemas.py, routes_discover.py, api/jobs.py) -------------------

export interface Focus {
  keywords: string[]
  method: string | null // null = the best gene method by evaluation
  exclude_hubs: boolean
  n_candidates: number // 1..25
  n_cards: number // 0..5
}

export interface DiscoveryResult {
  candidates: Record<string, unknown>
  gate_reports: Record<string, unknown>[]
  decision: { action: string; reason: string } | null
  cards: HypothesisCard[] // Critic-accepted only
  dropped: { gene: string; problems: string[] }[]
  abstract: string
  cited_pmids: string[]
  trace: TraceEvent[]
  stopped_by_budget: boolean
  error: string | null
  papers: Record<string, { pmid: string; title?: string; year?: number | string;
                           journal?: string; genes?: string[] }>
}

export interface DiscoverBody {
  disease_id: string
  version: number
  focus?: Partial<Focus>
}

/** POST /api/discoveries: 202 {discovery_id} or 200 {status, message} refusal */
export type DiscoverReply = { discovery_id: string } | { status: string; message: string }

export type DiscoveryStatus = 'queued' | 'running' | 'done' | 'failed'

export interface StepEvent {
  seq: number
  type: 'step'
  step: string
  status: string
  detail: Record<string, unknown>
}

export interface FinishedEvent {
  seq: number
  type: 'finished'
  status: DiscoveryStatus
  error: string | null
}

export type DiscoveryEvent = StepEvent | FinishedEvent

/** One entry of GET /api/discoveries */
export interface DiscoverySummary {
  id: string
  disease_id: string
  disease_name: string
  version: number
  focus: Focus
  status: DiscoveryStatus
  created_at: string
  finished_at: string | null
  error?: string | null
  /** "seed": the default discovery the startup seed ran (outside the public limits) */
  trigger?: 'seed'
  n_cards: number
}

/** GET /api/discoveries/{id} */
export interface DiscoveryDoc {
  id: string
  disease_id: string
  disease_name: string
  version: number
  focus: Focus
  status: DiscoveryStatus
  created_at: string
  finished_at: string | null
  error?: string | null
  result: DiscoveryResult | null
  report: ReportDoc | null
  events: DiscoveryEvent[]
}

// ---- report (discovery/report.py) ---------------------------------------------------------

export interface ParagraphBlock {
  type: 'paragraph'
  text: string
  cites: string[] // PMIDs; numbered only if in the References list
}

export interface NoteBlock {
  type: 'note'
  text: string
}

export interface TableBlock {
  type: 'table'
  number: number
  caption: string
  columns: string[]
  rows: (string | number | null)[][]
}

export interface FigureBlock {
  type: 'figure'
  number: number
  caption: string
  graph: Cytoscape
}

export interface CardBlock {
  type: 'card'
  card: HypothesisCard
  ref_numbers: Record<string, number> // pmid -> reference number
}

export interface LiteratureBlock {
  type: 'literature'
  label: string // "retrieved literature (not reviewed by the Critic)"
  papers: { pmid: string; title: string | null; year: number | string | null;
            journal: string | null }[]
}

export interface ReferenceItem {
  n: number
  pmid: string
  title: string
  year: number | string | null
  journal: string | null
}

export interface ReferencesBlock {
  type: 'references'
  items: ReferenceItem[]
}

export type Block =
  | ParagraphBlock
  | NoteBlock
  | TableBlock
  | FigureBlock
  | CardBlock
  | LiteratureBlock
  | ReferencesBlock

export interface Section {
  id: string
  number: string | null
  title: string
  blocks: Block[]
}

export interface ReportDoc {
  title: string
  disease_id: string
  disease_name: string
  version: number
  focus: Focus
  generated_at: string
  in_silico: string
  sections: Section[]
}

// ---- the compute cluster (src/alzgraph/cluster, GET /api/cluster) --------------------

export interface ClusterResource {
  id: string
  kind: 'cloud' | 'physical'
  slots: number
  speed: number
  available: boolean
  window_left_s: number | null
  reason: string
  running: string[]
  free_slots: number
}

export interface ClusterJob {
  id: string
  kind: string
  state: 'queued' | 'placed' | 'running' | 'done' | 'failed' | 'cancelled'
  resource: string | null
  attempts: number
  submitted_at: number
  started_at: number | null
  finished_at: number | null
  disease_id: string | null
  version: number | null
}

export interface ClusterTrace {
  seq: number
  ts: number
  from: string | null
  to: string | null
  type: string
  job: string | null
}

export interface ClusterState {
  enabled: boolean
  policy: string | null
  resources: ClusterResource[]
  jobs: ClusterJob[]
  trace: ClusterTrace[]
}
