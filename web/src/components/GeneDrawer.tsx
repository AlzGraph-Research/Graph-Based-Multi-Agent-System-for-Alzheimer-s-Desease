import { useEffect, type ReactNode } from 'react'
import type { GeneDetail, PathwayDetail } from '@/api/types'
import { useApi } from '@/api/useApi'
import { ExternalLink } from '@/components/ExternalLink'
import { Notice } from '@/components/Notice'
import { fmt, fmtP, isReactome, openTargetsUrl, pubmedUrl, reactomeUrl } from '@/lib/format'
import { useRun } from '@/state/run'

export type Selection = { kind: 'gene' | 'pathway'; id: string }

const GENE_METHODS: Record<string, string> = {
  rwr: 'Random walk with restart',
  rwr_degnorm: 'Random walk, degree-normalised',
  sp: 'Shortest paths to seeds',
  aa: 'Adamic-Adar link prediction',
}

const PATHWAY_METHODS: Record<string, string> = {
  rwr_mass: 'Random-walk mass',
  rwr_sqrt: 'Random-walk mass / √size',
  sp_mean: 'Mean shortest-path closeness',
  aa_mean: 'Mean Adamic-Adar',
}

const RETRIEVED_LABEL = 'retrieved literature (not reviewed by the Critic)'

/** Side panel with the details of one gene or pathway of the selected run. Gene and pathway
 *  names inside it are buttons that move the panel to that gene or pathway. */
export function GeneDrawer({ gene, pathway, onSelect, onClose }: {
  gene?: string
  pathway?: string
  onSelect: (s: Selection) => void
  onClose: () => void
}) {
  const { diseaseId, version } = useRun()
  const base = diseaseId && version !== null
    ? `/runs/${encodeURIComponent(diseaseId)}/v/${version}` : null
  const path = base && (gene ? `${base}/genes/${encodeURIComponent(gene)}`
                             : pathway ? `${base}/pathways/${encodeURIComponent(pathway)}` : null)
  const { data, error, loading } = useApi<GeneDetail | PathwayDetail>(path)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <aside aria-label={gene ? `Gene ${gene}` : `Pathway ${pathway}`}
           className="fixed top-0 right-0 z-40 flex h-screen w-[420px] max-w-full flex-col border-l border-rule bg-white shadow-[-6px_0_18px_rgba(0,0,0,0.06)]">
      <div className="flex items-center justify-between border-b border-rule bg-panel px-5 py-2">
        <span className="text-[0.68rem] font-medium tracking-[0.08em] text-ink-muted">
          {gene ? 'GENE' : 'PATHWAY'}
        </span>
        <button type="button" onClick={onClose} aria-label="Close details"
                className="rounded-sm px-2 text-lg leading-none text-ink-muted hover:bg-accent hover:text-ink">
          ×
        </button>
      </div>
      <div className="flex-1 overflow-y-auto px-5 pt-4 pb-8">
        {loading && <Notice>Loading…</Notice>}
        {error && <Notice tone="error">Could not load the details ({error}).</Notice>}
        {data && gene && <GeneView d={data as GeneDetail} onSelect={onSelect} />}
        {data && !gene && <PathwayView d={data as PathwayDetail} onSelect={onSelect} />}
      </div>
    </aside>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-5">
      <h3 className="mb-1.5 text-[0.68rem] font-medium tracking-[0.08em] text-ink-muted uppercase">{title}</h3>
      {children}
    </section>
  )
}

function Pick({ s, children, onSelect }: { s: Selection; children: ReactNode; onSelect: (s: Selection) => void }) {
  return (
    <button type="button" onClick={() => onSelect(s)}
            className="text-left text-primary underline-offset-2 hover:underline">
      {children}
    </button>
  )
}

function Tag({ children }: { children: ReactNode }) {
  return <span className="rounded-sm border border-rule bg-panel px-1.5 py-px text-[0.72rem]">{children}</span>
}

function GeneView({ d, onSelect }: { d: GeneDetail; onSelect: (s: Selection) => void }) {
  const novel = Object.values(d.scores).some((s) => s.rank !== null)
  return (
    <div className="text-[0.84rem]">
      <h2 className="font-serif text-[1.6rem] leading-tight font-semibold">{d.gene}</h2>
      {d.name && <p className="mt-0.5 text-ink-muted">{d.name}</p>}
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Tag>{d.is_seed ? 'Seed gene' : novel ? 'Novel candidate' : 'Network gene'}</Tag>
        <Tag>{fmt(d.degree)} interactions</Tag>
        {d.hub && <Tag>Hub</Tag>}
      </div>
      {d.gene_id && (
        <p className="mt-3">
          <ExternalLink href={openTargetsUrl(d.gene_id)}>Open Targets: {d.gene_id} ↗</ExternalLink>
        </p>
      )}

      <Section title="Ranking scores">
        <table className="journal-table">
          <thead><tr><th>Method</th><th className="num">Score</th><th className="num">Rank</th></tr></thead>
          <tbody>
            {Object.entries(d.scores).map(([m, s]) => (
              <tr key={m}>
                <td>{GENE_METHODS[m] ?? m}</td>
                <td className="num">{fmt(s.score)}</td>
                <td className="num">{s.rank ?? '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="caption">Rank among the novel candidates (seed genes are not ranked).</p>
      </Section>

      <Section title="Shortest paths to seed genes">
        {d.seed_paths.length === 0 ? <p className="text-ink-muted">None in the interaction network.</p> : (
          <ul className="space-y-0.5">
            {d.seed_paths.map((p) => (
              <li key={p.join('>')}>
                {p.map((g, i) => (
                  <span key={g}>
                    {i > 0 && <span className="text-ink-muted"> → </span>}
                    {i === 0 ? <b>{g}</b> : <Pick s={{ kind: 'gene', id: g }} onSelect={onSelect}>{g}</Pick>}
                  </span>
                ))}
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title={`Pathways (${d.pathways.length})`}>
        {d.pathways.length === 0 ? <p className="text-ink-muted">No pathway membership.</p> : (
          <ul className="max-h-48 space-y-0.5 overflow-y-auto">
            {d.pathways.map((p) => (
              <li key={p.id}>
                <Pick s={{ kind: 'pathway', id: p.id }} onSelect={onSelect}>{p.name}</Pick>
                {isReactome(p.id) && (
                  <> <ExternalLink href={reactomeUrl(p.id)} className="text-[0.72rem] text-ink-muted">{p.id} ↗</ExternalLink></>
                )}
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section title="Papers">
        <p className="caption mt-0 mb-1.5">{RETRIEVED_LABEL}</p>
        {d.papers.length === 0 ? <p className="text-ink-muted">No papers were retrieved for this gene.</p> : (
          <ul className="space-y-1.5">
            {d.papers.map((p, i) => (
              <li key={p.pmid ?? i} className="leading-snug">
                {p.pmid ? <ExternalLink href={pubmedUrl(p.pmid)}>{p.title ?? `PMID ${p.pmid}`}</ExternalLink> : p.title}
                <span className="text-ink-muted"> {[p.journal, p.year].filter(Boolean).join(', ')}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  )
}

function PathwayView({ d, onSelect }: { d: PathwayDetail; onSelect: (s: Selection) => void }) {
  // The project's rule: a pathway is "known" when enriched in seeds (p < 0.05) with >= 2 seed members.
  const known = d.p_value < 0.05 && d.seeds.length >= 2
  return (
    <div className="text-[0.84rem]">
      <h2 className="font-serif text-[1.4rem] leading-tight font-semibold">{d.name}</h2>
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Tag>{known ? 'Known disease pathway' : 'New (weak support)'}</Tag>
        <Tag>{fmt(d.size)} genes</Tag>
        <Tag>{d.seeds.length} seeds</Tag>
      </div>
      <p className="mt-3">
        {isReactome(d.id) ? <ExternalLink href={reactomeUrl(d.id)}>Reactome: {d.id} ↗</ExternalLink>
                          : <span className="text-ink-muted">{d.id}</span>}
      </p>
      <p className="mt-2 text-ink-muted">
        Seed enrichment: p = {fmtP(d.p_value)}, q = {fmtP(d.q_value)}
      </p>

      <Section title="Pathway scores">
        <table className="journal-table">
          <thead><tr><th>Method</th><th className="num">Score</th></tr></thead>
          <tbody>
            {Object.entries(d.scores).map(([m, s]) => (
              <tr key={m}><td>{PATHWAY_METHODS[m] ?? m}</td><td className="num">{fmt(s)}</td></tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section title={`Seed genes (${d.seeds.length})`}>
        <p className="leading-relaxed">
          {d.seeds.length === 0 ? <span className="text-ink-muted">None.</span> : d.seeds.map((g, i) => (
            <span key={g}>{i > 0 && ', '}<Pick s={{ kind: 'gene', id: g }} onSelect={onSelect}>{g}</Pick></span>
          ))}
        </p>
      </Section>

      <Section title={`Novel candidates (${d.novel.length})`}>
        {d.novel.length === 0 ? <p className="text-ink-muted">None.</p> : (
          <table className="journal-table">
            <thead><tr><th className="num">#</th><th>Gene</th><th className="num">Score</th></tr></thead>
            <tbody>
              {d.novel.slice(0, 15).map((n) => (
                <tr key={n.gene}>
                  <td className="num">{n.rank}</td>
                  <td><Pick s={{ kind: 'gene', id: n.gene }} onSelect={onSelect}>{n.gene}</Pick></td>
                  <td className="num">{fmt(n.score)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {d.novel.length > 15 && <p className="caption">Top 15 of {d.novel.length}, by the best gene method.</p>}
      </Section>
    </div>
  )
}
