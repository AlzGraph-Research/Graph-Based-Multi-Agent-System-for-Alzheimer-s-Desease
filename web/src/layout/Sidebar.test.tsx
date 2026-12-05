import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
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
    <MemoryRouter>
      <RunContext.Provider value={value}>
        <Sidebar />
      </RunContext.Provider>
    </MemoryRouter>,
  )
}

describe('Sidebar', () => {
  afterEach(cleanup)

  it('links to the user guide above the disease selector', () => {
    renderSidebar()
    const link = screen.getByRole('link', { name: /How to use/ })
    expect(link.getAttribute('href')).toBe('/guide')
  })

  it('renders the four workflow groups and the pathways label', () => {
    renderSidebar()
    for (const g of ['1 · COLLECT', '2 · GRAPH', '3 · DISCOVER', '4 · RESULTS']) {
      expect(screen.getByText(g)).toBeTruthy()
    }
    expect(screen.getByText('Pathways (Reactome + KEGG)')).toBeTruthy()
    for (const label of ['Open Targets', 'STRING', 'PubMed', 'Knowledge graph', 'New pathways',
                         'Reports & evaluation', 'Ask the agents']) {
      expect(screen.getByText(label)).toBeTruthy()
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
