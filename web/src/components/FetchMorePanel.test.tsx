import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { SettingsSchema, VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { FetchMorePanel } from './FetchMorePanel'

const SETTINGS = {
  seed_min_score: 0.5, max_seeds: 300, partners_per_seed: 10, string_min_score: 700,
  include_kegg: true, papers_per_gene: 5,
}

const SCHEMA: SettingsSchema = {
  fetch_more: { opentargets: ['max_seeds', 'seed_min_score'],
                string: ['partners_per_seed', 'string_min_score'],
                pathways: ['include_kegg', 'refresh'], pubmed: ['papers_per_gene'] },
  ranges: { seed_min_score: { min: 0.05, max: 1, type: 'float' },
            max_seeds: { min: 30, max: 600, type: 'int' },
            partners_per_seed: { min: 5, max: 50, type: 'int' },
            string_min_score: { min: 400, max: 950, type: 'int' },
            papers_per_gene: { min: 1, max: 20, type: 'int' } },
  defaults: SETTINGS,
  reruns: { opentargets: ['string', 'pathways', 'pubmed', 'graph', 'ranking', 'evaluation', 'evidence', 'snapshot'],
            string: ['string', 'pathways', 'pubmed', 'graph', 'ranking', 'evaluation', 'evidence', 'snapshot'],
            pathways: ['pathways', 'pubmed', 'graph', 'ranking', 'evaluation', 'evidence', 'snapshot'],
            pubmed: ['evidence', 'snapshot'] },
}

const v = (n: number, over: Partial<VersionMeta> = {}): VersionMeta => ({
  disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease', version: n, status: 'done',
  agents: { opentargets: 'done', string: 'done', pathways: 'done', pubmed: 'done' },
  settings: SETTINGS, parent: n > 1 ? n - 1 : null, changed: {}, trigger: 'seed',
  created_at: '', finished_at: '', counts: null, best_auroc: null, error: null, gates: [], ...over,
})

function state(versions: VersionMeta[], selected: number, over: Partial<RunState> = {}): RunState {
  const done = versions.filter((m) => m.status === 'done')
  return {
    runs: [{ disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease',
             default_version: done.length ? done[done.length - 1].version : null, versions }],
    diseaseId: 'MONDO_0004975', version: selected,
    meta: versions.find((m) => m.version === selected) ?? null,
    loading: false, error: null, setRun: () => {}, refresh: async () => {}, live: null, ...over,
  }
}

function renderPanel(agent: 'string' | 'pubmed' | 'pathways', run: RunState) {
  return render(
    <MemoryRouter>
      <RunContext.Provider value={run}>
        <FetchMorePanel agent={agent} />
      </RunContext.Provider>
    </MemoryRouter>,
  )
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

describe('FetchMorePanel', () => {
  let fetchMock: ReturnType<typeof vi.fn>
  beforeEach(() => {
    fetchMock = vi.fn(async (url: string) => {
      if (String(url).endsWith('/settings/schema')) return json(SCHEMA)
      return json({ detail: 'unexpected' }, 500)
    })
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('renders exactly the two STRING inputs, prefilled from the version', async () => {
    renderPanel('string', state([v(1)], 1))
    const partners = await screen.findByLabelText('Partners per seed') as HTMLInputElement
    const confidence = screen.getByLabelText('Minimum confidence') as HTMLInputElement
    expect(screen.getAllByRole('spinbutton')).toHaveLength(2)
    expect(screen.queryByRole('checkbox')).toBeNull()
    expect(partners.value).toBe('10')
    expect(partners.min).toBe('5')
    expect(partners.max).toBe('50')
    expect(confidence.value).toBe('700')
    expect(screen.getByText(/This will rerun STRING, pathways, PubMed counts/)).toBeTruthy()
    expect(screen.getByText(/; the Open Targets data is reused\./)).toBeTruthy()
  })

  it('is disabled with a reason while a version of the disease is collecting', async () => {
    renderPanel('string', state([v(1), v(2, { status: 'running', trigger: 'fetch_more' })], 1))
    const partners = await screen.findByLabelText('Partners per seed') as HTMLInputElement
    expect(partners.disabled).toBe(true)
    expect((screen.getByRole('button', { name: /Fetch more/ }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText(/v2 is still collecting/)).toBeTruthy()
  })

  it('Pathways: names every reused source in one plural sentence', async () => {
    renderPanel('pathways', state([v(1)], 1))
    expect(await screen.findByText(/; the Open Targets and STRING data are reused\./)).toBeTruthy()
  })

  it('PubMed: the gene search is also blocked while another version collects', async () => {
    renderPanel('pubmed', state([v(1), v(2, { status: 'queued', trigger: 'fetch_more' })], 1))
    const gene = await screen.findByLabelText('Gene symbol') as HTMLInputElement
    expect(gene.disabled).toBe(true)
  })

  it('is disabled when the selected version is not the latest finished one', async () => {
    renderPanel('string', state([v(1), v(2)], 1))
    await screen.findByLabelText('Partners per seed')
    expect((screen.getByRole('button', { name: /Fetch more/ }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText(/builds on the latest finished version, v2/)).toBeTruthy()
  })

  it('starts a version, selects it and shows the 429 run-limit message', async () => {
    const setRun = vi.fn()
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (String(url).endsWith('/settings/schema')) return json(SCHEMA)
      const body = JSON.parse(String(init?.body))
      if (body.params.partners_per_seed === 25) return json(v(2, { status: 'queued', trigger: 'fetch_more' }), 202)
      return json({ detail: "Today's run limit for the public demo is reached. Try again after 00:00 UTC." }, 429)
    })
    renderPanel('string', state([v(1)], 1, { setRun }))
    fireEvent.change(await screen.findByLabelText('Partners per seed'), { target: { value: '25' } })
    fireEvent.click(screen.getByRole('button', { name: /Fetch more/ }))
    await waitFor(() => expect(setRun).toHaveBeenCalledWith('MONDO_0004975', 2))
    const [, init] = fetchMock.mock.calls.find(([u]) => String(u).endsWith('/fetch-more'))!
    expect(JSON.parse(String(init.body))).toEqual(
      { agent: 'string', params: { partners_per_seed: 25, string_min_score: 700 } })

    fireEvent.change(screen.getByLabelText('Partners per seed'), { target: { value: '30' } })
    fireEvent.click(screen.getByRole('button', { name: /Fetch more/ }))
    expect((await screen.findByText(/run limit for the public demo/)).textContent).toContain('00:00 UTC')
  })

  it('shows the live progress of the selected version while it collects', async () => {
    renderPanel('string', state([v(1), v(2, { status: 'running', trigger: 'fetch_more' })], 2, {
      live: { events: [], agents: { opentargets: 'done', string: 'running' }, status: 'running',
              done: false, error: null },
    }))
    expect(await screen.findByRole('list', { name: 'Agent progress' })).toBeTruthy()
  })

  it('PubMed: searches papers for one gene and reports how many were added', async () => {
    const onChanged = vi.fn()
    fetchMock.mockImplementation(async (url: string) =>
      String(url).endsWith('/settings/schema') ? json(SCHEMA) : json({ added: 3 }))
    render(
      <MemoryRouter>
        <RunContext.Provider value={state([v(1)], 1)}>
          <FetchMorePanel agent="pubmed" onChanged={onChanged} />
        </RunContext.Provider>
      </MemoryRouter>,
    )
    expect(await screen.findByLabelText('Papers per gene')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Gene symbol'), { target: { value: 'APOE' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search papers' }))
    expect(await screen.findByText('Added 3 papers for APOE.')).toBeTruthy()
    expect(onChanged).toHaveBeenCalled()
    const [, init] = fetchMock.mock.calls.find(([u]) => String(u).endsWith('/fetch-more'))!
    expect(JSON.parse(String(init.body))).toEqual({ agent: 'pubmed', params: {}, gene: 'APOE' })
  })

  it('Pathways: offers the KEGG and refresh switches', async () => {
    renderPanel('pathways', state([v(1, { settings: { ...SETTINGS, include_kegg: false } })], 1))
    const kegg = await screen.findByLabelText('Include KEGG pathways') as HTMLInputElement
    expect(kegg.checked).toBe(false)
    expect((screen.getByLabelText('Re-fetch pathway data') as HTMLInputElement).checked).toBe(false)
    expect(screen.queryByRole('spinbutton')).toBeNull()
  })
})
