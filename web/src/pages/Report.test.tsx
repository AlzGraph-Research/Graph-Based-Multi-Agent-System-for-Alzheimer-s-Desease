import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { Link, MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { DiscoveryDoc, Focus } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { Report } from './Report'

const focus: Focus = { keywords: [], method: null, exclude_hubs: false, n_candidates: 10, n_cards: 5 }

function doc(id: string, title: string): DiscoveryDoc {
  return {
    id, disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease', version: 1, focus,
    status: 'done', created_at: '2026-12-04T00:00:00+00:00', finished_at: null, events: [],
    result: null,
    report: { title, disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease', version: 1,
              focus, generated_at: '2026-12-04T00:00:00+00:00', in_silico: 'in silico',
              sections: [] },
  }
}

const noRun = { runs: [], diseaseId: 'MONDO_0004975', version: 1, meta: null, loading: false,
                error: null, setRun: () => {}, refresh: async () => {}, live: null } as RunState

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Report', () => {
  it('does not show the previous report while another one loads', async () => {
    let releaseB: (r: Response) => void = () => {}
    vi.stubGlobal('fetch', vi.fn((url: string) => url.endsWith('/aaa')
      ? Promise.resolve(new Response(JSON.stringify(doc('aaa', 'Report A'))))
      : new Promise<Response>((r) => { releaseB = r })))
    render(
      <RunContext.Provider value={noRun}>
        <MemoryRouter initialEntries={['/disease/MONDO_0004975/reports/aaa']}>
          <Link to="/disease/MONDO_0004975/reports/bbb">next</Link>
          <Routes><Route path="/disease/:diseaseId/reports/:discoveryId" element={<Report />} /></Routes>
        </MemoryRouter>
      </RunContext.Provider>,
    )
    expect(await screen.findByRole('heading', { name: 'Report A' })).toBeTruthy()
    fireEvent.click(screen.getByText('next'))
    expect(screen.queryByText('Report A')).toBeNull()
    expect(screen.getByText(/Loading the report/)).toBeTruthy()
    await act(async () => releaseB(new Response(JSON.stringify(doc('bbb', 'Report B')))))
    expect(await screen.findByRole('heading', { name: 'Report B' })).toBeTruthy()
  })

  it('prints the report from the Download PDF button', async () => {
    const print = vi.fn()
    vi.stubGlobal('print', print)
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(JSON.stringify(doc('aaa', 'Report A'))))))
    render(
      <RunContext.Provider value={noRun}>
        <MemoryRouter initialEntries={['/disease/MONDO_0004975/reports/aaa']}>
          <Routes><Route path="/disease/:diseaseId/reports/:discoveryId" element={<Report />} /></Routes>
        </MemoryRouter>
      </RunContext.Provider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Download PDF' }))
    expect(print).toHaveBeenCalledOnce()
  })

  it('moves a report opened under another disease to its own', async () => {
    const parkinson = { ...doc('aaa', 'Report P'), disease_id: 'D2', version: 1 }
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(JSON.stringify(parkinson)))))
    function Where() {
      const l = useLocation()
      return <div data-testid="where">{l.pathname + l.search}</div>
    }
    render(
      <RunContext.Provider value={noRun}>
        <MemoryRouter initialEntries={['/disease/D1/reports/aaa']}>
          <Where />
          <Routes><Route path="/disease/:diseaseId/reports/:discoveryId" element={<Report />} /></Routes>
        </MemoryRouter>
      </RunContext.Provider>,
    )
    await screen.findByRole('heading', { name: 'Report P' })
    expect(screen.getByTestId('where').textContent).toBe('/disease/D2/reports/aaa?v=1')
  })

  it('selects the report version in the sidebar, replacing the history entry', async () => {
    const setRun = vi.fn()
    const state = { runs: [], diseaseId: 'MONDO_0004975', version: 2, meta: null, loading: false,
                    error: null, setRun, refresh: async () => {}, live: null } as RunState
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(JSON.stringify(doc('aaa', 'Report A'))))))
    render(
      <RunContext.Provider value={state}>
        <MemoryRouter initialEntries={['/disease/MONDO_0004975/reports/aaa']}>
          <Routes><Route path="/disease/:diseaseId/reports/:discoveryId" element={<Report />} /></Routes>
        </MemoryRouter>
      </RunContext.Provider>,
    )
    expect(await screen.findByRole('heading', { name: 'Report A' })).toBeTruthy()
    expect(setRun).toHaveBeenCalledWith('MONDO_0004975', 1, { replace: true })
  })

  it('leaves the selection alone when it already matches the report', async () => {
    const setRun = vi.fn()
    const state = { runs: [], diseaseId: 'MONDO_0004975', version: 1, meta: null, loading: false,
                    error: null, setRun, refresh: async () => {}, live: null } as RunState
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(JSON.stringify(doc('aaa', 'Report A'))))))
    render(
      <RunContext.Provider value={state}>
        <MemoryRouter initialEntries={['/disease/MONDO_0004975/reports/aaa']}>
          <Routes><Route path="/disease/:diseaseId/reports/:discoveryId" element={<Report />} /></Routes>
        </MemoryRouter>
      </RunContext.Provider>,
    )
    expect(await screen.findByRole('heading', { name: 'Report A' })).toBeTruthy()
    expect(setRun).not.toHaveBeenCalled()
  })
})
