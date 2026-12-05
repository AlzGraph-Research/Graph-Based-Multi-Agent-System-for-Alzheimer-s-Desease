import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CollectEvent, VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { RunProgress, VersionTrace } from './RunProgress'

const RUNNING: CollectEvent[] = [
  { seq: 1, type: 'agent', agent: 'opentargets', status: 'running', message: 'collecting', counts: {} },
  { seq: 2, type: 'agent', agent: 'opentargets', status: 'done',
    message: '512 associated genes downloaded (of 4100), 120 used as seeds',
    counts: { associations: 4100, genes: 512, seeds: 120 } },
  { seq: 3, type: 'agent', agent: 'string', status: 'running', message: 'collecting', counts: {} },
]

function row(name: RegExp) {
  return screen.getByText(name).closest('li')!
}

describe('RunProgress', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows a done glyph for Open Targets and a running glyph for STRING', () => {
    render(<RunProgress events={RUNNING} status="running" diseaseId="EFO_1" version={1} />)
    expect(row(/^Open Targets/).textContent).toContain('●')
    expect(row(/^STRING/).textContent).toContain('◐')
    expect(row(/^Pathways/).textContent).toContain('○')
    expect(row(/^PubMed/).textContent).toContain('○')
  })

  it('shows the latest message and the counts as short pairs', () => {
    render(<RunProgress events={RUNNING} status="running" diseaseId="EFO_1" version={1} />)
    const ot = row(/^Open Targets/)
    expect(ot.textContent).toContain('120 used as seeds')
    expect(within(ot).getByText(/associations 4,100/)).toBeTruthy()
    expect(within(ot).getByText(/seeds 120/)).toBeTruthy()
  })

  it('lists the stages and the gate results once they arrive', () => {
    const events: CollectEvent[] = [
      ...RUNNING,
      { seq: 4, type: 'stage', stage: 'graph', status: 'done', message: '900 nodes, 2000 edges' },
      { seq: 5, type: 'gate', name: 'enough_seeds', passed: true, flagged: [],
        metrics: { suggest: 'opentargets' }, message: '120 seed genes are in the network.' },
      { seq: 6, type: 'gate', name: 'literature_coverage', passed: false, flagged: ['X'],
        metrics: { suggest: 'pubmed' }, message: '2 of the top 10 candidates have papers.' },
    ]
    render(<RunProgress events={events} status="running" diseaseId="EFO_1" version={1} />)
    expect(row(/^Merge into graph/).textContent).toContain('●')
    expect(row(/^Merge into graph/).textContent).toContain('900 nodes')
    expect(row(/^Rank candidates/).textContent).toContain('○')
    expect(screen.getByText('120 seed genes are in the network.')).toBeTruthy()
    expect(screen.getByText('2 of the top 10 candidates have papers.')).toBeTruthy()
    expect(screen.getByText(/1 of 2 data gates pass/)).toBeTruthy()
  })

  it('keeps one row per gate, with its latest result', () => {
    const gate = (seq: number, passed: boolean, message: string): CollectEvent =>
      ({ seq, type: 'gate', name: 'enough_seeds', passed, flagged: [], metrics: {}, message })
    render(<RunProgress events={[...RUNNING, gate(4, false, 'first'), gate(5, true, 'second')]}
                        status="running" diseaseId="EFO_1" version={1} />)
    expect(screen.queryByText('first')).toBeNull()
    expect(screen.getByText('second')).toBeTruthy()
    expect(screen.getByText(/1 of 1 data gates pass/)).toBeTruthy()
  })

  it('shows the error of a failed run', () => {
    const events: CollectEvent[] = [
      ...RUNNING,
      { seq: 4, type: 'agent', agent: 'string', status: 'failed', message: 'HTTPError: 503', counts: {} },
      { seq: 5, type: 'finished', status: 'failed', error: 'HTTPError: 503' },
    ]
    render(<RunProgress events={events} status="failed" diseaseId="EFO_1" version={1} />)
    expect(row(/^STRING/).textContent).toContain('✕')
    expect(screen.getByRole('alert').textContent).toContain('HTTPError: 503')
  })

  it('shows the queue position while the run waits', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify([
      { disease_id: 'EFO_0', version: 1, position: 0, status: 'running' },
      { disease_id: 'EFO_1', version: 1, position: 1, status: 'queued' },
    ]))))
    render(<RunProgress events={[]} status="queued" diseaseId="EFO_1" version={1} />)
    expect(await screen.findByText(/Position 1 in the queue/)).toBeTruthy()
  })
})

const V1: VersionMeta = {
  disease_id: 'EFO_1', disease_name: 'D', version: 1, status: 'done', agents: {},
  settings: { partners_per_seed: 10 }, parent: null, changed: {}, trigger: 'user',
  created_at: '', finished_at: null, counts: null, best_auroc: null, error: null, gates: [],
}

function withRun(ui: ReactNode, setRun = vi.fn()) {
  const value: RunState = {
    runs: [{ disease_id: 'EFO_1', disease_name: 'D', default_version: 1, versions: [V1] }],
    diseaseId: 'EFO_1', version: 1, meta: V1, loading: false, error: null, setRun,
    refresh: async () => {}, live: null,
  }
  render(<RunContext.Provider value={value}>{ui}</RunContext.Provider>)
  return setRun
}

const AUTO: CollectEvent[] = [
  { seq: 7, type: 'decision', action: 'fetch_more', agent: 'string',
    params: { partners_per_seed: 20 }, reason: 'The network is sparse.', accepted: true },
  { seq: 8, type: 'child', version: 2 },
  { seq: 9, type: 'finished', status: 'done', error: null },
]

describe('RunProgress: the Orchestrator', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows the automatic fetch-more decision and opens the version it started', () => {
    const setRun = withRun(<RunProgress events={[...RUNNING, ...AUTO]} status="done"
                                        diseaseId="EFO_1" version={1} />)
    const log = screen.getByRole('list', { name: 'Orchestrator decisions' })
    expect(log.textContent).toContain(
      'Orchestrator: asked STRING for more (Partners per seed 10 → 20) — The network is sparse.')
    expect(log.textContent).toContain('Started version v2 (automatic)')
    fireEvent.click(within(log).getByRole('button', { name: /Open v2/ }))
    expect(setRun).toHaveBeenCalledWith('EFO_1', 2)
  })

  it('marks a decision that was not applied and shows notes', () => {
    render(<RunProgress events={[
      { seq: 1, type: 'decision', action: 'fetch_more', agent: 'pubmed',
        params: { papers_per_gene: 99 }, accepted: false,
        reason: 'The decision was ignored: out of range' },
      { seq: 2, type: 'note', message: 'No language model is configured.' },
    ]} status="done" diseaseId="EFO_1" version={1} />)
    const log = screen.getByRole('list', { name: 'Orchestrator decisions' })
    expect(log.textContent).toContain('asked PubMed for more (Papers per gene → 99), not applied')
    expect(screen.getByText('No language model is configured.')).toBeTruthy()
  })

  it('has no Orchestrator section without its events', () => {
    render(<RunProgress events={RUNNING} status="running" diseaseId="EFO_1" version={1} />)
    expect(screen.queryByRole('list', { name: 'Orchestrator decisions' })).toBeNull()
  })

  it("loads a finished version's decision trace once", async () => {
    const fetchMock = vi.fn(async (_url: string) => new Response(JSON.stringify(AUTO)))
    vi.stubGlobal('fetch', fetchMock)
    withRun(<VersionTrace diseaseId="EFO_1" version={1} />)
    expect(await screen.findByText(/asked STRING for more/)).toBeTruthy()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0][0])).toContain('/api/runs/EFO_1/v/1/trace')
  })
})
