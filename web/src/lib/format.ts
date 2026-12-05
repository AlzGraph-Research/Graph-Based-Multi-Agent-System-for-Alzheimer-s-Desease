// Number formatting and outbound links shared by the data pages.

/** Mirrors alzgraph.agents.graph.IN_SILICO_LINE: shown on every result page. */
export const IN_SILICO_LINE =
  'These are in-silico hypotheses from a knowledge graph, not clinical findings.'

/** Mirrors alzgraph.discovery.report.LITERATURE_LABEL: papers that get no citation number. */
export const RETRIEVED_LABEL = 'retrieved literature (not reviewed by the Critic)'

/** Readable names of the gene ranking methods a discovery can use. */
export const GENE_METHOD_NAMES: Record<string, string> = {
  rwr: 'Random walk with restart',
  rwr_degnorm: 'Degree-normalised RWR',
  sp: 'Shortest paths',
  aa: 'Adamic-Adar link prediction',
}

/** Integers with thousands separators; other numbers to `digits` significant places. */
export function fmt(v: string | number | null | undefined, digits = 3): string {
  if (v === null || v === undefined || v === '') return '–'
  if (typeof v === 'string') return v
  if (!Number.isFinite(v)) return '–'
  if (Number.isInteger(v)) return v.toLocaleString('en-US')
  return Number(v.toPrecision(digits)).toString()
}

/** p-values: plain to three decimals, scientific when small. */
export function fmtP(p: number | null | undefined): string {
  if (p === null || p === undefined || !Number.isFinite(p)) return '–'
  return p < 0.001 ? p.toExponential(1) : p.toFixed(3)
}

export const openTargetsUrl = (ensemblId: string) =>
  `https://platform.opentargets.org/target/${encodeURIComponent(ensemblId)}`

export const reactomeUrl = (id: string) =>
  `https://reactome.org/content/detail/${encodeURIComponent(id)}`

export const pubmedUrl = (pmid: string) =>
  `https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(pmid)}/`

export const keggUrl = (id: string) =>
  `https://www.kegg.jp/pathway/${encodeURIComponent(id)}`

/** Reactome stable ids look like R-HSA-123456. */
export const isReactome = (id: string) => /^R-[A-Z]{3}-\d+$/.test(id)

/** KEGG human pathway ids look like hsa04010. */
export const isKegg = (id: string) => /^hsa\d{5}$/.test(id)

/** The outbound link of a pathway id (Reactome or KEGG), or null for other ids. */
export function pathwayLink(id: string): { href: string; source: string } | null {
  if (isReactome(id)) return { href: reactomeUrl(id), source: 'Reactome' }
  if (isKegg(id)) return { href: keggUrl(id), source: 'KEGG' }
  return null
}

/** Readable wording of the Orchestrator's gate decisions. */
export const ACTIONS: Record<string, string> = {
  accept: 'keep the ranking',
  rerank_degree_normalised: 'rerank with degree-normalised RWR',
  exclude_hubs: 'exclude hub genes',
  fetch_more_literature: 'fetch more literature',
  answer_with_caveat: 'continue with a caveat',
}

/** Status glyphs of a run version: ● done, ◐ running, ○ waiting, ✕ failed. */
export const RUN_GLYPH: Record<string, { glyph: string; label: string; className: string }> = {
  done: { glyph: '●', label: 'done', className: 'text-ok' },
  running: { glyph: '◐', label: 'running', className: 'text-primary' },
  queued: { glyph: '○', label: 'waiting', className: 'text-ink-muted' },
  failed: { glyph: '✕', label: 'failed', className: 'text-destructive' },
}

/** How a run version came about (VersionMeta.trigger). */
export const TRIGGER_LABEL: Record<string, string> = {
  user: 'Initial', fetch_more: 'Fetch more', auto: 'Automatic (Orchestrator)', seed: 'Seed',
}

/** Where a version came from. Both startup versions have trigger "seed": v1 (no parent) is
 *  the bundled release snapshot, its child the KEGG collection run at startup. */
export function versionOrigin(m: { trigger: string; parent: number | null }): string {
  if (m.trigger === 'seed') return m.parent === null ? 'Bundled snapshot' : 'Startup KEGG collection'
  return TRIGGER_LABEL[m.trigger] ?? m.trigger
}

/** Readable names of the collection settings a fetch-more can change. */
export const SETTING_LABEL: Record<string, string> = {
  seed_min_score: 'Minimum association score',
  max_seeds: 'Maximum seed genes',
  partners_per_seed: 'Partners per seed',
  string_min_score: 'Minimum confidence',
  include_kegg: 'Include KEGG pathways',
  refresh: 'Re-fetch pathway data',
  papers_per_gene: 'Papers per gene',
}

/** A setting's value for display: booleans as yes/no. */
export const settingValue = (v: unknown): string =>
  typeof v === 'boolean' ? (v ? 'yes' : 'no') : v === null || v === undefined ? '–' : String(v)
