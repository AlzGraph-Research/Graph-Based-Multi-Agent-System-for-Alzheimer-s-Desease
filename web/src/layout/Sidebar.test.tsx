import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it } from 'vitest'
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
})
