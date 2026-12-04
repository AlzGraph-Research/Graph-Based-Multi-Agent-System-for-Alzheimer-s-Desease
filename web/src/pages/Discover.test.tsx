import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { VersionDetail, VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { Discover } from './Discover'

const meta: VersionMeta = {
  disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease', version: 1, status: 'done',
  agents: { opentargets: 'done', string: 'done', pathways: 'done', pubmed: 'done' },
  settings: {}, parent: null, changed: {}, trigger: 'seed', created_at: '', finished_at: '',
  counts: null, best_auroc: null, error: null,
}

const run: RunState = {
  runs: [{ disease_id: meta.disease_id, disease_name: meta.disease_name, default_version: 1,
           versions: [meta] }],
  diseaseId: meta.disease_id, version: 1, meta, loading: false, error: null, setRun: () => {},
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
    <MemoryRouter initialEntries={['/discover?d=MONDO_0004975&v=1']}>
      <RunContext.Provider value={run}>
        <Routes>
          <Route path="/discover" element={<Discover />} />
          <Route path="/reports/:id" element={<p>report page</p>} />
        </Routes>
        <Where />
      </RunContext.Provider>
    </MemoryRouter>,
  )
}

async function toFocusStep() {
  expect(screen.getByText(/STEP 1 OF 3/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /Next/ }))
  expect(await screen.findByText(/STEP 2 OF 3/)).toBeTruthy()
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
    expect(screen.getByTestId('where').textContent).toBe('/discover?d=MONDO_0004975&v=1')
    expect(screen.getByText(/STEP 2 OF 3/)).toBeTruthy()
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
    expect(await screen.findByText(/STEP 3 OF 3/)).toBeTruthy()
    expect(posted).toEqual({ disease_id: 'MONDO_0004975', version: 1, focus: {
      keywords: ['lipid'], method: 'sp', exclude_hubs: true, n_candidates: 10, n_cards: 5 } })
  })

  it('follows the live progress and opens the report when the discovery is done', async () => {
    reply = () => new Response(JSON.stringify({ discovery_id: 'abc' }), { status: 202 })
    renderDiscover()
    await toFocusStep()
    fireEvent.click(screen.getByRole('button', { name: /Run agents/ }))
    expect(await screen.findByText(/STEP 3 OF 3/)).toBeTruthy()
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
    expect(screen.getByTestId('where').textContent).toBe('/reports/abc?d=MONDO_0004975&v=1')
  })
})
