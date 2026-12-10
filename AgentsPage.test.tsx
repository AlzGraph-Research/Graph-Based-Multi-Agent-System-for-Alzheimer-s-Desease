import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { CollectEvent, VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { AgentsPage } from './AgentsPage'

// jsdom has no canvas: a stand-in cytoscape that records what is drawn.
const drawn = vi.hoisted(() => ({ added: [] as unknown[] }))
vi.mock('cytoscape', () => {
  const coll = () => ({ forEach: vi.fn(), nonempty: () => true })
  return {
    default: vi.fn(() => ({
      destroy: vi.fn(), batch: (f: () => void) => f(), nodes: coll, edges: coll,
      remove: vi.fn(), getElementById: coll, add: vi.fn((e) => drawn.added.push(e)),
    })),
  }
})

const meta: VersionMeta = {
  disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease', version: 2, status: 'done',
  agents: { opentargets: 'done', string: 'done', pathways: 'done', pubmed: 'done' },
  settings: {}, parent: 1, changed: {}, trigger: 'fetch_more', created_at: '', finished_at: '',
  counts: null, best_auroc: null, error: null, gates: [],
}
const run: RunState = {
  runs: [], diseaseId: meta.disease_id, version: 2, meta, loading: false, error: null,
  setRun: () => {}, refresh: async () => {}, live: null,
}
const TRACE: CollectEvent[] = [
  { seq: 1, type: 'agent', agent: 'opentargets', status: 'running', message: 'collecting', counts: {} },
  { seq: 2, type: 'agent', agent: 'opentargets', status: 'done', message: '120 genes', counts: {} },
  { seq: 3, type: 'finished', status: 'done', error: null },
]
const CLUSTER = {
  enabled: true, policy: 'rules', jobs: [], trace: [],
  resources: [{ id: 'laptop-1', kind: 'physical', slots: 1, speed: 2, available: true,
                window_left_s: 5400, reason: 'asleep', running: [], free_slots: 1 }],
}

function renderPage(cluster: object = { enabled: false, policy: null, resources: [], jobs: [], trace: [] }) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
    String(url).endsWith('/cluster') ? cluster : TRACE))))
  return render(
    <MemoryRouter>
      <RunContext.Provider value={run}><AgentsPage /></RunContext.Provider>
    </MemoryRouter>,
  )
}

describe('AgentsPage', () => {
  beforeEach(() => { drawn.added = [] })
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers() })

  it("replays the run's messages and steps through them", async () => {
    renderPage()
    expect(await screen.findByText('3 / 3')).toBeTruthy()
    expect(screen.getByTestId('current-message').textContent).toContain('version finished')
    expect(screen.getByTestId('agent-network')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Previous message'))
    expect(screen.getByText('2 / 3')).toBeTruthy()
    expect(screen.getByTestId('current-message').textContent)
      .toBe('Open Targets → Knowledge graph: 120 genes')
    fireEvent.click(screen.getAllByText(/collect: collecting/)[0])
    expect(screen.getByText('1 / 3')).toBeTruthy()
    expect(drawn.added.at(-1)).toMatchObject({ data: { source: 'orchestrator', target: 'opentargets' } })
  })

  it('says when the cluster is off', async () => {
    renderPage()
    expect(await screen.findByText(/compute cluster is off/)).toBeTruthy()
  })

  it('lists the cluster resources when it is on', async () => {
    renderPage(CLUSTER)
    expect(await screen.findByText('laptop-1')).toBeTruthy()
    expect(screen.getByText(/1 h 30 min of sleep window left/)).toBeTruthy()
    expect(screen.getByText('Placement brain: rules')).toBeTruthy()
  })

  it('plays the run back', async () => {
    renderPage()
    await screen.findByText('3 / 3')
    vi.useFakeTimers()
    fireEvent.click(screen.getByText('Play'))
    expect(screen.getByText('1 / 3')).toBeTruthy()
    await act(async () => { vi.advanceTimersByTime(1000) })
    expect(screen.getByText('2 / 3')).toBeTruthy()
  })
})
