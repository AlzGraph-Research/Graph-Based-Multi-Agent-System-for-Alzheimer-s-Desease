import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { DiscoverySummary, VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { Reports } from './Reports'

const meta = { disease_id: 'D1', disease_name: 'Disease One', version: 2, status: 'done', agents: {},
               settings: {}, parent: null, changed: {}, trigger: 'manual', created_at: '2026-12-01T00:00:00+00:00',
               finished_at: null, counts: null, best_auroc: null, error: null, gates: [] } as unknown as VersionMeta

const state = { runs: [{ disease_id: 'D1', disease_name: 'Disease One', default_version: 2, versions: [meta] }],
                diseaseId: 'D1', version: 2, meta, loading: false, error: null, setRun: () => {},
                refresh: async () => {}, live: null } as RunState

const summary = {
  id: 'abc', disease_id: 'D1', disease_name: 'Disease One', version: 2,
  focus: { keywords: [], method: null, exclude_hubs: false, n_candidates: 10, n_cards: 5 },
  status: 'done', created_at: '2026-12-04T00:00:00+00:00', finished_at: null, n_cards: 3,
} as DiscoverySummary

const overview = { disease_id: 'D1', disease_name: 'Disease One', retrieved_at: '2026-12-02T00:00:00+00:00',
                   best_gene: 'rwr', best_pw: 'ora',
                   counts: { genes: 1240, seeds: 10, novel: 5, pathways: 30, ppi_edges: 900, genes_with_papers: 4, papers: 77 } }

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Reports', () => {
  it('shows the run overview above the reports', async () => {
    vi.stubGlobal('fetch', vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(
      url.includes('/runs/D1/v/2') ? { ...meta, overview } : [summary])))))
    render(
      <RunContext.Provider value={state}>
        <MemoryRouter initialEntries={['/disease/D1/reports?v=2']}>
          <Routes><Route path="/disease/:diseaseId/reports" element={<Reports />} /></Routes>
        </MemoryRouter>
      </RunContext.Provider>,
    )
    expect(await screen.findByText('Genes in the graph')).toBeTruthy()
    expect(screen.getByText('1,240')).toBeTruthy()
    const link = await screen.findByRole('link', { name: 'Candidate mechanisms' })
    expect(link.getAttribute('href')).toBe('/disease/D1/reports/abc?v=2')
  })
})
