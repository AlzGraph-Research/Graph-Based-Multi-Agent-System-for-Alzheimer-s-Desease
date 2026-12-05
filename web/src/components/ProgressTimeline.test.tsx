import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { DiscoveryEvent } from '@/api/types'
import { ProgressTimeline } from './ProgressTimeline'

afterEach(cleanup)

const started: DiscoveryEvent[] = [
  { seq: 1, type: 'step', step: 'candidates', status: 'running', detail: {} },
  { seq: 2, type: 'step', step: 'candidates', status: 'done', detail: { n_candidates: 3 } },
  { seq: 3, type: 'step', step: 'gates', status: 'running', detail: {} },
  { seq: 4, type: 'step', step: 'gates', status: 'done', detail: { passed: true } },
  { seq: 5, type: 'step', step: 'hypotheses', status: 'running', detail: {} },
]

const row = (name: RegExp) => screen.getByText(name).closest('li')!

describe('ProgressTimeline', () => {
  it('shows a step cut short in a finished job as a budget stop, not a failure', () => {
    render(<ProgressTimeline events={[...started,
      { seq: 6, type: 'finished', status: 'done', error: null }]} />)
    expect(row(/Write and review hypotheses/).dataset.state).toBe('stopped')
    expect(screen.getByText('Stopped at the budget limit.')).toBeTruthy()
    expect(screen.queryByText('Stopped here.')).toBeNull()
    expect(row(/Build the report/).dataset.state).toBe('done')
  })

  it('marks the running step failed when the job failed', () => {
    render(<ProgressTimeline events={[...started,
      { seq: 6, type: 'finished', status: 'failed', error: 'RuntimeError: discovery failed' }]} />)
    expect(row(/Write and review hypotheses/).dataset.state).toBe('failed')
    expect(screen.getByText('Stopped here.')).toBeTruthy()
    expect(screen.getByText('RuntimeError: discovery failed')).toBeTruthy()
  })
})
