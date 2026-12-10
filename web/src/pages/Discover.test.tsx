import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { VersionDetail, VersionMeta } from '@/api/types'
import { RunContext, RunProvider, type RunState } from '@/state/run'
import { Discover } from './Discover'

const meta: VersionMeta = {
  disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease', version: 1, status: 'done',
  agents: { opentargets: 'done', string: 'done', pathways: 'done', pubmed: 'done' },
  settings: {}, parent: null, changed: {}, trigger: 'seed', created_at: '', finished_at: '',
  counts: null, best_auroc: null, error: null, gates: [],
}

const run: RunState = {
  runs: [{ disease_id: meta.disease_id, disease_name: meta.disease_name, default_version: 1,
           versions: [meta] }],
  diseaseId: meta.disease_id, version: 1, meta, loading: false, error: null, setRun: () => {},
  refresh: async () => {}, live: null,
}

const detail: VersionDetail = {
  ...meta,
  overview: { disease_id: meta.disease_id, disease_name: meta.disease_name, retrieved_at: '',
              best_gene: 'rwr', best_pw: 'rwr_mass',
              counts: { genes: 1, seeds: 1, novel: 1, pathways: 1, ppi_edges: 1,
                        genes_with_papers: 1, papers: 1 } },
}

class FakeEventSource {
  static instances: FakeEventSource[] = []
  static readonly CLOSED = 2
  readyState = 1
  onerror: ((e: Event) => void) | null = null
  url: string
  private listeners = new Map<string, ((e: MessageEvent) => void)[]>()
  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }
  addEventListener(type: string, fn: (e: MessageEvent) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn])
  }
  close() { this.readyState = FakeEventSource.CLOSED }
  emit(type: string, data: { seq: number; [k: string]: unknown }) {
    const ev = new MessageEvent(type, { data: JSON.stringify(data), lastEventId: String(data.seq) })
    for (const fn of this.listeners.get(type) ?? []) fn(ev)
  }
}

function Where() {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

function renderDiscover() {
  return render(
    <MemoryRouter initialEntries={['/disease/MONDO_0004975/discover?v=1']}>
      <RunContext.Provider value={run}>
        <Routes>
          <Route path="/disease/:diseaseId/discover" element={<Discover />} />
          <Route path="/disease/:diseaseId/reports/:id" element={<p>report page</p>} />
        </Routes>
        <Where />
      </RunContext.Provider>
    </MemoryRouter>,
  )
}

async function toFocusStep() {
  expect(await screen.findByText('STEP 1 OF 2 · FOCUS')).toBeTruthy()
}

describe('Discover', () => {
  let posted: unknown
  let reply: () => Response

  beforeEach(() => {
    FakeEventSource.instances = []
    vi.stubGlobal('EventSource', FakeEventSource)
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posted = JSON.parse(String(init.body))
        return reply()
      }
      if (url === '/api/runs/MONDO_0004975/v/1') return new Response(JSON.stringify(detail))
      return new Response('{}', { status: 404 })
    }))
  })
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows a refusal message inline and stays on the page', async () => {
    reply = () => new Response(JSON.stringify(
      { status: 'daily', message: "Today's discovery limit is reached." }))
    renderDiscover()
    await toFocusStep()
    fireEvent.click(screen.getByRole('button', { name: /Run agents/ }))
    expect(await screen.findByText("Today's discovery limit is reached.")).toBeTruthy()
    expect(screen.getByTestId('where').textContent).toBe('/disease/MONDO_0004975/discover?v=1')
    expect(screen.getByText(/STEP 1 OF 2/)).toBeTruthy()
  })

  it('lists the best method first and posts the chosen focus', async () => {
    reply = () => new Response(JSON.stringify({ discovery_id: 'abc' }), { status: 202 })
    renderDiscover()
    await toFocusStep()
    const method = screen.getByLabelText(/Ranking method/) as HTMLSelectElement
    expect(await screen.findByRole('option', { name: 'Best by evaluation (rwr)' })).toBeTruthy()
    expect(method.options[0].textContent).toBe('Best by evaluation (rwr)')
    fireEvent.change(method, { target: { value: 'sp' } })
    const kw = screen.getByLabelText(/Mechanism keywords/)
    fireEvent.change(kw, { target: { value: 'lipid' } })
    fireEvent.keyDown(kw, { key: 'Enter' })
    fireEvent.click(screen.getByRole('checkbox', { name: /Exclude hub genes/ }))
    fireEvent.click(screen.getByRole('button', { name: /Run agents/ }))
    expect(await screen.findByText(/STEP 2 OF 2 · RUN/)).toBeTruthy()
    expect(posted).toEqual({ disease_id: 'MONDO_0004975', version: 1, focus: {
      keywords: ['lipid'], method: 'sp', exclude_hubs: true, n_candidates: 10, n_cards: 5 } })
  })

  it('keeps at most 10 keywords of at most 60 characters, as the API accepts', async () => {
    reply = () => new Response(JSON.stringify({ discovery_id: 'abc' }), { status: 202 })
    renderDiscover()
    await toFocusStep()
    const kw = screen.getByLabelText(/Mechanism keywords/)
    const words = Array.from({ length: 12 }, (_, i) => `k${i}`)
    fireEvent.change(kw, { target: { value: ['x'.repeat(70), ...words].join(', ') } })
    fireEvent.keyDown(kw, { key: 'Enter' })
    fireEvent.click(screen.getByRole('button', { name: /Run agents/ }))
    expect(await screen.findByText(/STEP 2 OF 2 · RUN/)).toBeTruthy()
    const sent = (posted as { focus: { keywords: string[] } }).focus.keywords
    expect(sent).toEqual(['x'.repeat(60), ...words.slice(0, 9)])
  })

  it('follows the live progress and opens the report when the discovery is done', async () => {
    reply = () => new Response(JSON.stringify({ discovery_id: 'abc' }), { status: 202 })
    renderDiscover()
    await toFocusStep()
    fireEvent.click(screen.getByRole('button', { name: /Run agents/ }))
    expect(await screen.findByText(/STEP 2 OF 2 · RUN/)).toBeTruthy()
    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    const es = FakeEventSource.instances[0]
    expect(es.url).toBe('/api/discoveries/abc/events')
    act(() => {
      es.emit('step', { seq: 1, type: 'step', step: 'candidates', status: 'running', detail: {} })
      es.emit('step', { seq: 2, type: 'step', step: 'candidates', status: 'done',
                        detail: { n_candidates: 10 } })
    })
    expect(screen.getByText(/10 candidates/)).toBeTruthy()
    act(() => es.emit('finished', { seq: 3, type: 'finished', status: 'done', error: null }))
    expect(await screen.findByText('report page')).toBeTruthy()
    expect(screen.getByTestId('where').textContent).toBe('/disease/MONDO_0004975/reports/abc?v=1')
  })
})

describe('Discover inside a disease', () => {
  const at = (status: VersionMeta['status'], error: string | null = null): VersionMeta =>
    ({ ...meta, status, error, agents: status === 'done' ? meta.agents : {} })
  let current: VersionMeta

  beforeEach(() => {
    FakeEventSource.instances = []
    current = meta
    vi.stubGlobal('EventSource', FakeEventSource)
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url === '/api/runs') {
        return new Response(JSON.stringify([{ disease_id: current.disease_id,
          disease_name: current.disease_name, default_version: current.status === 'done' ? 1 : null,
          versions: [current] }]))
      }
      if (url === '/api/queue') return new Response('[]')
      if (url.startsWith('/api/runs/')) return new Response(JSON.stringify(detail))
      return new Response('{}', { status: 404 })
    }))
  })
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  function renderLive() {
    return render(
      <MemoryRouter initialEntries={['/disease/MONDO_0004975/discover?v=1']}>
        <RunProvider>
          <Routes><Route path="/disease/:diseaseId/discover" element={<Discover />} /></Routes>
          <Where />
        </RunProvider>
      </MemoryRouter>,
    )
  }

  it('opens on Focus for a collected disease', async () => {
    renderLive()
    expect(await screen.findByRole('heading', { name: 'What should the agents look for?' })).toBeTruthy()
    expect(screen.getByText('STEP 1 OF 2 · FOCUS')).toBeTruthy()
  })

  it('follows a collecting disease, then opens Focus', async () => {
    current = at('running')
    renderLive()
    expect(await screen.findByText('STEP 1 OF 3 · COLLECT')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Collecting the data' })).toBeTruthy()
    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    current = at('done')
    act(() => FakeEventSource.instances[0].emit('finished',
      { seq: 1, type: 'finished', status: 'done', error: null }))
    expect(await screen.findByRole('heading', { name: 'What should the agents look for?' })).toBeTruthy()
    expect(screen.getByText('STEP 2 OF 3 · FOCUS')).toBeTruthy()
  })

  it('a failed collection stays on Collect with its error', async () => {
    current = at('failed', 'boom')
    renderLive()
    expect(await screen.findByText('STEP 1 OF 3 · COLLECT')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'What should the agents look for?' })).toBeNull()
  })

  it('Cancel on Focus goes to the disease reports', async () => {
    renderLive()
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(screen.getByTestId('where').textContent).toBe('/disease/MONDO_0004975/reports?v=1')
  })
})
