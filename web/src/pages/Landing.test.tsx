import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { RunSummary, VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { Landing } from './Landing'

const mk = (id: string, version: number, status: VersionMeta['status']): VersionMeta => ({
  disease_id: id, disease_name: `Disease ${id}`, version, status,
  agents: { opentargets: 'done', string: 'done', pathways: 'done', pubmed: 'done' },
  settings: {}, parent: null, changed: {}, trigger: 'seed', created_at: '2026-01-02T00:00:00',
  finished_at: '', counts: null, best_auroc: null, error: null, gates: [],
})

const runs: RunSummary[] = [
  { disease_id: 'D1', disease_name: 'Disease one', default_version: 2,
    versions: [mk('D1', 1, 'done'), mk('D1', 2, 'done')] },
  { disease_id: 'D3', disease_name: 'Disease three', default_version: null,
    versions: [mk('D3', 1, 'running')] },
]

const state = (r: RunSummary[], refresh = async () => {}): RunState => ({
  runs: r, diseaseId: null, version: null, meta: null, loading: false, error: null,
  setRun: () => {}, refresh, live: null,
})

function Probe() {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

function renderLanding(value: RunState) {
  return render(
    <MemoryRouter initialEntries={['/']}>
      <RunContext.Provider value={value}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/disease/*" element={<Probe />} />
        </Routes>
      </RunContext.Provider>
    </MemoryRouter>,
  )
}

const where = () => screen.getByTestId('where').textContent

async function search(text: string, option: string) {
  fireEvent.change(screen.getByRole('combobox'), { target: { value: text } })
  fireEvent.click(await screen.findByRole('option', { name: new RegExp(option) }, { timeout: 2000 }))
}

describe('Landing', () => {
  let reply: () => Response
  let posted: unknown
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        posted = JSON.parse(String(init.body))
        return reply()
      }
      if (String(url).startsWith('/api/diseases/search')) {
        return new Response(JSON.stringify([
          { id: 'D1', name: 'Disease one', description: '' },
          { id: 'NEW', name: 'New disease', description: '' },
        ]))
      }
      return new Response('{}', { status: 404 })
    }))
  })
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('picking a ready disease opens its Focus step', async () => {
    renderLanding(state(runs))
    await search('dis', 'Disease one')
    await waitFor(() => expect(where()).toBe('/disease/D1/discover?v=2'))
  })

  it('picking a new disease starts its collection, then opens discover', async () => {
    const refresh = vi.fn(async () => {})
    reply = () => new Response(JSON.stringify(mk('NEW', 1, 'queued')), { status: 202 })
    renderLanding(state(runs, refresh))
    await search('new', 'New disease')
    await waitFor(() => expect(where()).toBe('/disease/NEW/discover?v=1'))
    expect(posted).toEqual({ disease_id: 'NEW', disease_name: 'New disease' })
    expect(refresh).toHaveBeenCalled()
  })

  it('ignores a second pick while the collection is starting', async () => {
    let release: (r: Response) => void = () => {}
    const fetchMock = vi.mocked(fetch)
    reply = () => new Response('{}')
    fetchMock.mockImplementation(async (url, init) => {
      if (init?.method === 'POST') return new Promise<Response>((res) => { release = res })
      if (String(url).startsWith('/api/diseases/search')) {
        return new Response(JSON.stringify([{ id: 'NEW', name: 'New disease', description: '' }]))
      }
      return new Response('{}', { status: 404 })
    })
    renderLanding(state(runs))
    await search('new', 'New disease')
    await screen.findByText(/Starting the collection for New disease/)
    await search('new disease', 'New disease')
    const posts = () => fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST').length
    expect(posts()).toBe(1)
    release(new Response(JSON.stringify(mk('NEW', 1, 'queued')), { status: 202 }))
    await waitFor(() => expect(where()).toBe('/disease/NEW/discover?v=1'))
    expect(posts()).toBe(1)
  })

  it('shows the run limit message under the search', async () => {
    reply = () => new Response(JSON.stringify({ detail: 'Daily limit reached.' }), { status: 429 })
    renderLanding(state(runs))
    await search('new', 'New disease')
    expect(await screen.findByText('Daily limit reached.')).toBeTruthy()
    expect(screen.queryByTestId('where')).toBeNull()
  })

  it("a studied card opens the disease's reports", () => {
    renderLanding(state(runs))
    fireEvent.click(screen.getByRole('link', { name: /Disease one/ }))
    expect(where()).toBe('/disease/D1/reports')
  })

  it('a card shows the version it opens, with matching words', () => {
    renderLanding(state([
      { disease_id: 'D4', disease_name: 'Disease four', default_version: 2,
        versions: [mk('D4', 1, 'done'), mk('D4', 2, 'done'), mk('D4', 3, 'running')] },
      ...runs.slice(1),
    ]))
    const card = screen.getByRole('link', { name: /Disease four/ })
    expect(card.textContent).toContain('D4 · v2')
    expect(card.textContent).not.toContain('v3')
    expect(card.textContent).toContain('studied')
    expect(screen.getByRole('link', { name: /Disease three/ }).textContent).toContain('collecting')
  })

  it('a disease without a finished version opens its progress', () => {
    renderLanding(state(runs))
    fireEvent.click(screen.getByRole('link', { name: /Disease three/ }))
    expect(where()).toBe('/disease/D3/discover?v=1')
  })

  it('hides "Diseases studied" when nothing is studied', () => {
    renderLanding(state([]))
    expect(screen.queryByText('Diseases studied')).toBeNull()
  })
})
