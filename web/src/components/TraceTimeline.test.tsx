import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { TraceEvent } from '@/api/types'
import { TraceTimeline } from './TraceTimeline'

afterEach(cleanup)

const trace: TraceEvent[] = [
  { step: 'plan', kind: 'llm', ms: 12, detail: { call: 'plan', in_scope: true } },
  { step: 'run_tools', kind: 'tool', ms: 40, detail: { tool: 'find_candidates' } },
  { step: 'gate', kind: 'gate', ms: 3,
    detail: { name: 'ranking_sanity', passed: false, message: 'Too many hubs.' } },
  { step: 'decide', kind: 'decision', ms: 900,
    detail: { action: 'exclude_hubs', reason: 'Hubs dominate the ranking.' } },
]

describe('TraceTimeline', () => {
  it('shows one row per event, with the gate failing and the decision spelled out', () => {
    render(<TraceTimeline trace={trace} />)
    const rows = screen.getAllByRole('listitem')
    expect(rows).toHaveLength(4)
    expect(within(rows[2]).getByText(/failed/)).toBeTruthy()
    expect(within(rows[3]).getByText(/exclude hub genes/)).toBeTruthy()
    expect(within(rows[3]).getByText(/exclude hub genes\. Hubs dominate the ranking\./)).toBeTruthy()
    expect(within(rows[1]).getByText('40 ms')).toBeTruthy()
  })

  it('keeps the detail JSON inside a collapsed disclosure', () => {
    render(<TraceTimeline trace={trace} />)
    const first = screen.getAllByRole('listitem')[0]
    const details = first.querySelector('details')!
    expect(details.open).toBe(false)
    expect(details.textContent).toContain('"in_scope": true')
  })

  it('says so when there is no trace', () => {
    render(<TraceTimeline trace={[]} />)
    expect(screen.getByText(/No steps were recorded/)).toBeTruthy()
  })
})
