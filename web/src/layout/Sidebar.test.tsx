import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { useEffect } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { VersionMeta } from '@/api/types'
import { RunContext, RunProvider, type RunState } from '@/state/run'
import { DiseaseShell } from './DiseaseShell'
import { Sidebar } from './Sidebar'

const meta: VersionMeta = {
  disease_id: 'EFO_0000249',
  disease_name: 'Alzheimer disease',
  version: 2,
  status: 'running',
  agents: { opentargets: 'done', string: 'running', pathways: 'queued', pubmed: 'failed' },
  settings: {},
  parent: 1,
  changed: {},
  trigger: 'user',
  created_at: '2026-12-04T00:00:00Z',
  finished_at: null,
  counts: null,
  best_auroc: null,
  error: null,
  gates: [],
}

const state: RunState = {
  runs: [{ disease_id: meta.disease_id, disease_name: meta.disease_name, default_version: 1,
           versions: [{ ...meta, version: 1, status: 'done' }, meta] }],
  diseaseId: meta.disease_id,
  version: 2,
  meta,
  loading: false,
  error: null,
  setRun: () => {},
  refresh: async () => {},
  live: null,
}

function renderSidebar(value: RunState = state) {
  return render(
    <MemoryRouter initialEntries={['/disease/EFO_0000249/reports?v=2']}>
      <RunContext.Provider value={value}>
        <Sidebar />
      </RunContext.Provider>
    </MemoryRouter>,
  )
}

describe('Sidebar', () => {
  afterEach(cleanup)

  it('heads the sidebar with the disease and links back to all diseases', () => {
    renderSidebar()
    expect(screen.getByRole('link', { name: /All diseases/ }).getAttribute('href')).toBe('/')
    expect(screen.getByText('DISEASE')).toBeTruthy()
    expect(screen.getByText('Alzheimer disease')).toBeTruthy()
    expect(screen.getByText('EFO_0000249')).toBeTruthy()
    expect(screen.queryByRole('combobox')).toBeNull()
  })

  it('has a primary link to a new discovery and a link to the guide', () => {
    renderSidebar()
    const run = screen.getByRole('link', { name: 'Run a new discovery' })
    expect(run.getAttribute('href')).toBe('/disease/EFO_0000249/discover?v=2')
    expect(screen.getByRole('link', { name: /About & how to use/ }).getAttribute('href')).toBe('/guide')
  })

  it('renders the groups and labels with links scoped to the disease', () => {
    renderSidebar()
    expect(screen.getByText('COLLECTED DATA')).toBeTruthy()
    expect(screen.getByText('EXPLORE')).toBeTruthy()
    expect(screen.getByText('Pathways (Reactome + KEGG)')).toBeTruthy()
    const hrefs: Record<string, string> = {
      Reports: '/disease/EFO_0000249/reports?v=2',
      'Open Targets': '/disease/EFO_0000249/data/opentargets?v=2',
      STRING: '/disease/EFO_0000249/data/string?v=2',
      Pathways: '/disease/EFO_0000249/data/pathways?v=2',
      PubMed: '/disease/EFO_0000249/data/pubmed?v=2',
      'Knowledge graph': '/disease/EFO_0000249/graph?v=2',
      'Ask the agents': '/disease/EFO_0000249/ask?v=2',
    }
    for (const [name, href] of Object.entries(hrefs)) {
      expect(screen.getByRole('link', { name: new RegExp(`^${name}`) }).getAttribute('href')).toBe(href)
    }
  })

  it('shows a status glyph per agent from meta.agents', () => {
    renderSidebar()
    expect(screen.getByRole('link', { name: /STRING/ }).textContent).toContain('◐')
    expect(screen.getByRole('link', { name: /Open Targets/ }).textContent).toContain('●')
    expect(screen.getByRole('link', { name: /Pathways/ }).textContent).toContain('○')
    expect(screen.getByRole('link', { name: /PubMed/ }).textContent).toContain('✕')
  })

  it('follows the live agent statuses of a collecting run', () => {
    renderSidebar({ ...state, live: {
      events: [], status: 'running', done: false, error: null,
      agents: { opentargets: 'done', string: 'done', pathways: 'running', pubmed: 'queued' },
    } })
    expect(screen.getByRole('link', { name: /STRING/ }).textContent).toContain('●')
    expect(screen.getByRole('link', { name: /Pathways/ }).textContent).toContain('◐')
    expect(screen.getByRole('link', { name: /PubMed/ }).textContent).toContain('○')
  })

  it('lists the versions newest first with origin, changes and status; picking selects', () => {
    const setRun = vi.fn()
    const v1 = { ...meta, version: 1, status: 'done' as const, trigger: 'seed' as const, parent: null }
    const v2 = { ...meta, version: 2, status: 'done' as const, trigger: 'seed' as const,
                 changed: { include_kegg: [false, true] as [unknown, unknown] } }
    const v3 = { ...meta, version: 3, status: 'running' as const, trigger: 'auto' as const, parent: 2 }
    renderSidebar({ ...state, setRun, version: 2, meta: v2,
                    runs: [{ ...state.runs[0], default_version: 2, versions: [v1, v2, v3] }] })
    const list = screen.getByRole('list', { name: 'DATA VERSION' })
    const items = within(list).getAllByRole('button')
    expect(items.map((b) => b.textContent?.slice(0, 2))).toEqual(['v3', 'v2', 'v1'])
    expect(items[0].textContent).toContain('Automatic (Orchestrator)')
    expect(items[0].textContent).toContain('◐')
    expect(items[1].textContent).toContain('Include KEGG pathways no → yes')
    expect(items[1].getAttribute('aria-current')).toBe('true')
    expect(items[1].textContent).toContain('Startup KEGG collection')
    expect(items[2].textContent).toContain('Bundled snapshot')
    fireEvent.click(items[0])
    expect(setRun).toHaveBeenCalledWith(meta.disease_id, 3)
  })
})

describe('DiseaseShell', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  function renderShell(url: string) {
    const fetchMock = vi.fn(async (u: string) => String(u).endsWith('/runs')
      ? new Response(JSON.stringify(state.runs))
      : new Response('{}', { status: 404 }))
    vi.stubGlobal('fetch', fetchMock)
    function Page() {
      useEffect(() => { void fetch('/api/per-run-call') }, [])
      return <p>the page</p>
    }
    render(
      <MemoryRouter initialEntries={[url]}>
        <RunProvider>
          <Routes>
            <Route path="/disease/:diseaseId/*" element={<DiseaseShell />}>
              <Route path="reports" element={<Page />} />
            </Route>
            <Route path="/" element={<p>landing</p>} />
          </Routes>
        </RunProvider>
      </MemoryRouter>,
    )
    return fetchMock
  }

  it('shows a notice instead of the page for a disease that was not studied', async () => {
    const fetchMock = renderShell('/disease/NOPE/reports')
    expect(await screen.findByText('This disease has not been studied yet.')).toBeTruthy()
    expect(screen.queryByText('the page')).toBeNull()
    expect(screen.getByRole('link', { name: /Search for it/ }).getAttribute('href')).toBe('/')
    expect(fetchMock.mock.calls.map(([u]) => String(u))).toEqual(['/api/runs'])
  })

  it('renders the page for a studied disease', async () => {
    renderShell('/disease/EFO_0000249/reports')
    expect(await screen.findByText('the page')).toBeTruthy()
    expect(screen.queryByText(/not been studied/)).toBeNull()
  })
})
