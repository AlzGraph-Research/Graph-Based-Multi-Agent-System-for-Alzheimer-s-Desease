import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '@/api/client'
import type { Cytoscape, GeneDetail, NodeKind, PathwayDetail, PathwayTable } from '@/api/types'
import { errorText, useApi } from '@/api/useApi'
import { CytoGraph } from '@/components/CytoGraph'
import { Figure } from '@/components/Figure'
import { GeneDrawer, type Selection } from '@/components/GeneDrawer'
import { GraphLegend } from '@/components/GraphLegend'
import { Notice } from '@/components/Notice'
import { PageHeader } from '@/components/PageHeader'
import { IN_SILICO_LINE } from '@/lib/format'
import { useRun } from '@/state/run'
import { runProblem } from '@/state/runStatus'

const MIN_NODES = 20
const MAX_NODES = 150
const DEFAULT_NODES = 60

/** null when the request answered 404; other failures are thrown. */
async function getOrNull<T>(path: string): Promise<T | null> {
  try {
    return await api.get<T>(path)
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null
    throw e
  }
}

/** A gene symbol or alias, a pathway id, or words from a pathway name -> one graph centre. */
async function resolve(base: string, q: string): Promise<Selection | null> {
  const enc = encodeURIComponent(q)
  const g = await getOrNull<GeneDetail>(`${base}/genes/${enc}`)
  if (g) return { kind: 'gene', id: g.gene }
  const p = await getOrNull<PathwayDetail>(`${base}/pathways/${enc}`)
  if (p) return { kind: 'pathway', id: p.id }
  const t = await api.get<PathwayTable>(`${base}/pathways?keywords=${enc}`)
  return t.rows[0] ? { kind: 'pathway', id: t.rows[0].pathway_id } : null
}

/** The merged knowledge graph around one gene or pathway, with a details drawer. */
export function GraphPage() {
  const run = useRun()
  const problem = runProblem(run)
  const base = problem ? null : `/runs/${encodeURIComponent(run.diseaseId!)}/v/${run.version}`

  return (
    <article>
      <PageHeader eyebrow="2 · GRAPH" title="Knowledge graph" />
      <div className="prose-serif max-w-[44rem]">
        <p>
          The four agents’ data merged into one graph: seed genes from Open Targets, protein–protein
          interactions from STRING, and pathway membership from Reactome. The ranking algorithms run
          on this graph. Each view shows the neighbourhood of one gene or pathway, starting with the
          top-ranked novel candidate; click a node to see its scores, pathways, shortest paths to the
          seed genes and papers.
        </p>
      </div>
      {/* Keyed by run: another run starts again from its own default view. */}
      {problem ? <Notice tone={problem.tone} className="mt-4">{problem.text}</Notice>
               : <Explorer key={base} base={base!} />}
    </article>
  )
}

/** Search, size slider, legend, the network and the details drawer for one run. */
function Explorer({ base }: { base: string }) {
  const [center, setCenter] = useState<Selection | null>(null) // null: the top-ranked candidate
  const [selected, setSelected] = useState<Selection | null>(null)
  const [query, setQuery] = useState('')
  const [searchNote, setSearchNote] = useState<string | null>(null)
  const [slider, setSlider] = useState(DEFAULT_NODES)
  const [maxNodes, setMaxNodes] = useState(DEFAULT_NODES)

  // Refetch once the slider rests, not on every step of a drag.
  useEffect(() => {
    const t = setTimeout(() => setMaxNodes(slider), 250)
    return () => clearTimeout(t)
  }, [slider])

  const path = `${base}/graph?max_nodes=${maxNodes}${center ? `&center=${encodeURIComponent(center.id)}` : ''}`
  const { data, error, loading } = useApi<Cytoscape>(path, { keep: true })

  const onSelect = useCallback((id: string, kind: NodeKind) => {
    if (kind !== 'disease') setSelected({ kind: kind === 'pathway' ? 'pathway' : 'gene', id })
  }, [])
  const close = useCallback(() => setSelected(null), [])

  async function search(e: FormEvent) {
    e.preventDefault()
    const q = query.trim()
    if (!q) return
    setSearchNote(null)
    try {
      const hit = await resolve(base, q)
      if (!hit) {
        setSearchNote(`No gene or pathway in this graph matches “${q}”.`)
        return
      }
      setCenter(hit)
      setSelected(hit)
    } catch (err) {
      setSearchNote(`The search failed (${errorText(err)}).`)
    }
  }

  // The API puts the centre node first.
  const centreId = data?.nodes[0]?.data.id
  const centreName = data?.nodes[0]?.data.label

  return (
    <>
      <div className="mt-6 flex flex-wrap items-end gap-x-8 gap-y-3 border-y border-rule py-3 text-[0.84rem]">
        <form onSubmit={search} className="flex items-end gap-2" role="search">
          <label className="flex flex-col gap-1">
            <span className="text-[0.7rem] text-ink-muted">Gene or pathway</span>
            <input value={query} onChange={(e) => setQuery(e.target.value)}
                   placeholder="e.g. PRKACA or amyloid"
                   className="h-8 w-64 rounded-sm border border-input bg-white px-2 outline-none focus:border-primary" />
          </label>
          <button type="submit"
                  className="h-8 rounded-sm bg-primary px-3 font-medium text-primary-foreground hover:opacity-90">
            Show
          </button>
          {center && (
            <button type="button" onClick={() => { setCenter(null); setQuery('') }}
                    className="h-8 px-1 text-ink-muted underline-offset-2 hover:underline">
              Reset
            </button>
          )}
        </form>
        <label className="flex flex-col gap-1">
          <span className="text-[0.7rem] text-ink-muted">Max nodes: <b className="text-ink tabular-nums">{slider}</b></span>
          <input type="range" min={MIN_NODES} max={MAX_NODES} step={10} value={slider}
                 onChange={(e) => setSlider(Number(e.target.value))}
                 className="h-8 w-48 accent-primary" />
        </label>
      </div>
      {searchNote && <Notice className="mt-3">{searchNote}</Notice>}

      <div className="mt-4"><GraphLegend kinds={['seed', 'novel', 'gene', 'pathway']} edges /></div>
      {error && <Notice tone="error" className="mt-3">The server could not load the graph ({error}).</Notice>}
      {!data && loading && <Notice className="mt-3">Loading the graph…</Notice>}
      {data && data.nodes.length === 0 && <Notice className="mt-3">This view has no nodes.</Notice>}
      {data && data.nodes.length > 0 && (
        <Figure number={1} caption={<>
          Neighbourhood of <b>{centreName}</b>{!center && ' (the top-ranked candidate)'}:
          {' '}{data.nodes.length} nodes and {data.edges.length} edges
          {loading && ' — updating…'}. Scroll to zoom, drag to pan, click a node for details.
        </>}>
          <div className="mt-2">
            <CytoGraph elements={data} centre={centreId} onSelect={onSelect} height={560}
                       label={`Knowledge graph around ${centreName}`} />
          </div>
        </Figure>
      )}
      <p className="caption italic">{IN_SILICO_LINE}</p>

      {selected && (
        <GeneDrawer key={`${selected.kind}:${selected.id}`}
                    gene={selected.kind === 'gene' ? selected.id : undefined}
                    pathway={selected.kind === 'pathway' ? selected.id : undefined}
                    onSelect={setSelected} onClose={close} />
      )}
    </>
  )
}
