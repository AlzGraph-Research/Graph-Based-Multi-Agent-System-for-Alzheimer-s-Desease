import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CollectEvent } from '@/api/types'
import { RunProgress } from './RunProgress'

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
