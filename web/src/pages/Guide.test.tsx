import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { SettingsSchema } from '@/api/types'
import { Guide } from './Guide'

const SCHEMA: SettingsSchema = {
  fetch_more: {
    opentargets: ['max_seeds', 'seed_min_score'], string: ['partners_per_seed', 'string_min_score'],
    pathways: ['include_kegg', 'refresh'], pubmed: ['papers_per_gene'],
  },
  ranges: {
    seed_min_score: { min: 0.05, max: 1, type: 'float' }, max_seeds: { min: 30, max: 600, type: 'int' },
    partners_per_seed: { min: 5, max: 50, type: 'int' }, string_min_score: { min: 400, max: 950, type: 'int' },
    papers_per_gene: { min: 1, max: 20, type: 'int' },
  },
  defaults: { seed_min_score: 0.5, max_seeds: 300, partners_per_seed: 10, string_min_score: 700,
              include_kegg: true, papers_per_gene: 5 },
  reruns: {
    opentargets: ['string', 'pathways', 'pubmed', 'graph', 'ranking', 'evaluation', 'evidence', 'snapshot'],
    string: ['string', 'pathways', 'pubmed', 'graph', 'ranking', 'evaluation', 'evidence', 'snapshot'],
    pathways: ['pathways', 'pubmed', 'graph', 'ranking', 'evaluation', 'evidence', 'snapshot'],
    pubmed: ['evidence', 'snapshot'],
  },
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderGuide() {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response(JSON.stringify(SCHEMA)))))
  render(<MemoryRouter><Guide /></MemoryRouter>)
}

describe('Guide', () => {
  it('opens with About AlzGraph and Table 1', async () => {
    renderGuide()
    expect(screen.getByRole('heading', { level: 2, name: 'About AlzGraph' })).toBeTruthy()
    expect(screen.getByText('The system mapped to the project requirements.')).toBeTruthy()
    expect(screen.getByText('ABOUT & HOW TO USE')).toBeTruthy()
  })

  it('never refers to the old sidebar groups', async () => {
    renderGuide()
    expect(screen.queryByText(/1 · collect|choose a disease .* in the sidebar/i)).toBeNull()
  })

  it('walks through both paths: a new disease and one already collected', async () => {
    renderGuide()
    expect(screen.getByRole('heading', { level: 1, name: 'How to use AlzGraph' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: /Study a new disease/ })).toBeTruthy()
    expect(screen.getByRole('heading', { name: /Explore a disease that is already collected/ })).toBeTruthy()
    expect(screen.getByRole('heading', { name: /Not enough data\? Fetch more/ })).toBeTruthy()
    expect(screen.getByRole('heading', { name: /Data versions/ })).toBeTruthy()
  })

  it('shows the default collection settings and their ranges from the API', async () => {
    renderGuide()
    const table = (await screen.findByText(/Default collection settings/)).closest('table')!
    const row = within(table).getByText('Minimum association score').closest('tr')!
    expect(row.textContent).toContain('0.5')
    expect(row.textContent).toContain('0.05–1')
    const kegg = within(table).getByText('Include KEGG pathways').closest('tr')!
    expect(kegg.textContent).toContain('yes')
  })

  it('says which steps a fetch-more reruns and which data it reuses', async () => {
    renderGuide()
    const table = (await screen.findByText(/What a fetch-more on each page reruns/)).closest('table')!
    const pubmed = within(table).getAllByText('PubMed')[0].closest('tr')!
    expect(pubmed.textContent).toContain('evidence papers')
    expect(pubmed.textContent).toContain('Open Targets, STRING, Pathways')
    const ot = within(table).getAllByText('Open Targets')[0].closest('tr')!
    expect(ot.textContent).toMatch(/Open Targets data \(seeds are picked again/)
  })
})
