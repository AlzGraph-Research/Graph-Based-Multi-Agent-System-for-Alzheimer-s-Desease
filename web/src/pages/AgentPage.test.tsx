import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AgentPage as AgentPageData, VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { AgentPage } from './AgentPage'

// jsdom has no canvas: stand in for the cytoscape renderer, keep the real <CytoGraph> container.
vi.mock('cytoscape', () => ({
  default: vi.fn(() => ({ on: vi.fn(), one: vi.fn(), destroy: vi.fn(),
                         layout: vi.fn(() => ({ run: vi.fn() })) })),
}))

const meta: VersionMeta = {
  disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease', version: 1, status: 'done',
  agents: { opentargets: 'done', string: 'done', pathways: 'done', pubmed: 'done' },
  settings: {}, parent: null, changed: {}, trigger: 'seed', created_at: '', finished_at: '',
  counts: null, best_auroc: null, error: null, gates: [],
}

function state(over: Partial<RunState> = {}): RunState {
  return { runs: [{ disease_id: meta.disease_id, disease_name: meta.disease_name,
                    default_version: 1, versions: [meta] }],
           diseaseId: meta.disease_id, version: 1, meta, loading: false, error: null,
           setRun: () => {}, refresh: async () => {}, live: null, ...over }
}

const STRING_PAGE: AgentPageData<'string'> = {
  summary: [{ label: 'Nodes', value: 670 }, { label: 'Edges', value: 5380 },
            { label: 'Seeds mapped', value: 93 }, { label: 'Partners', value: 577 }],
  table: [{ gene: 'TP53', degree: 109, is_seed: false }, { gene: 'APP', degree: 40, is_seed: true }],
  chart: null,
  graph: {
    nodes: [{ data: { id: 'APP', label: 'APP', kind: 'seed' } },
            { data: { id: 'TP53', label: 'TP53', kind: 'gene' } }],
    edges: [{ data: { id: 'APP--TP53', source: 'APP', target: 'TP53', kind: 'ppi', weight: 0.9 } }],
  },
}

const SCHEMA = {
  fetch_more: { opentargets: [], string: ['partners_per_seed', 'string_min_score'], pathways: [],
                pubmed: [] },
  ranges: { partners_per_seed: { min: 5, max: 50, type: 'int' },
            string_min_score: { min: 400, max: 950, type: 'int' } },
  defaults: { partners_per_seed: 10, string_min_score: 700 },
  reruns: { opentargets: [], string: ['string', 'ranking'], pathways: [], pubmed: [] },
}

/** The calls that fetched agent data (the fetch-more panel also loads its settings schema). */
const dataCalls = (m: ReturnType<typeof vi.fn>) =>
  m.mock.calls.filter(([u]) => !String(u).endsWith('/settings/schema'))

function renderAt(path: string, run: RunState = state()) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <RunContext.Provider value={run}>
        <Routes>
          <Route path="/disease/:diseaseId/data/:agent" element={<AgentPage />} />
        </Routes>
      </RunContext.Provider>
    </MemoryRouter>,
  )
}

describe('AgentPage', () => {
  let fetchMock: ReturnType<typeof vi.fn>
  beforeEach(() => {
    fetchMock = vi.fn(async (url: string) => new Response(JSON.stringify(
      String(url).endsWith('/settings/schema') ? SCHEMA : STRING_PAGE)))
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('renders the STRING summary labels, the table and a graph container', async () => {
    renderAt('/disease/MONDO_0004975/data/string')
    for (const label of ['Nodes', 'Edges', 'Seeds mapped', 'Partners']) {
      expect(await screen.findByText(label)).toBeTruthy()
    }
    expect(screen.getByText('5,380')).toBeTruthy()
    expect(screen.getByText('TP53')).toBeTruthy()
    expect(screen.getByTestId('cyto-graph')).toBeTruthy()
    expect(screen.getByText(/What this agent does/)).toBeTruthy()
    expect(screen.getByText(/protein–protein interactions/)).toBeTruthy()
    expect(String(dataCalls(fetchMock)[0][0])).toBe('/api/runs/MONDO_0004975/v/1/agents/string')
    expect(await screen.findByLabelText('Partners per seed')).toBeTruthy()
    expect(screen.getByText(/in-silico hypotheses/)).toBeTruthy()
  })

  it('shows the API error detail in a notice instead of crashing', async () => {
    fetchMock.mockImplementation(async (url: string) => String(url).endsWith('/settings/schema')
      ? new Response(JSON.stringify(SCHEMA))
      : new Response(JSON.stringify({ detail: 'version is running' }), { status: 409 }))
    renderAt('/disease/MONDO_0004975/data/string')
    expect((await screen.findByRole('alert')).textContent).toContain('version is running')
  })

  it('explains an unknown version instead of fetching', () => {
    renderAt('/disease/MONDO_0004975/data/string', state({ meta: null, version: 7 }))
    expect(screen.getByText(/v7/)).toBeTruthy()
    expect(dataCalls(fetchMock)).toEqual([])
  })

  it('explains a version that is still collecting', () => {
    renderAt('/disease/MONDO_0004975/data/string', state({ meta: { ...meta, status: 'running',
                                                 agents: { string: 'running' } } }))
    expect(screen.getByText(/still collecting/)).toBeTruthy()
    expect(dataCalls(fetchMock)).toEqual([])
  })
})
