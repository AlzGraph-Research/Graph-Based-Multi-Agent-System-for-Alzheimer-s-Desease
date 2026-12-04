import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { RunSummary, VersionMeta } from '@/api/types'
import { RunProvider, useRun } from './run'

function version(n: number, status: VersionMeta['status'] = 'done'): VersionMeta {
  return { disease_id: 'D1', disease_name: 'Disease one', version: n, status, agents: {},
           settings: {}, parent: null, changed: {}, trigger: 'seed', created_at: '',
           finished_at: null, counts: null, best_auroc: null, error: null }
}

const RUNS: RunSummary[] = [
  { disease_id: 'D1', disease_name: 'Disease one', default_version: 2,
    versions: [version(1), version(2), version(3, 'running')] },
  { disease_id: 'D2', disease_name: 'Disease two', default_version: 1,
    versions: [{ ...version(1), disease_id: 'D2', disease_name: 'Disease two' }] },
]

function Probe() {
  const { diseaseId, version, meta } = useRun()
  return <output>{`${diseaseId}|${version}|${meta?.disease_name ?? '-'}`}</output>
}

function renderAt(url: string) {
  render(
    <MemoryRouter initialEntries={[url]}>
      <RunProvider><Probe /></RunProvider>
    </MemoryRouter>,
  )
}

describe('RunProvider', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(RUNS))))
  })
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it("defaults to the first run's default version", async () => {
    renderAt('/')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('D1|2|Disease one'))
  })

  it('reads the selection from ?d=&v=', async () => {
    renderAt('/graph?d=D2&v=1')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('D2|1|Disease two'))
  })

  it('uses the default version when only ?d= is given', async () => {
    renderAt('/graph?d=D1')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('D1|2|Disease one'))
  })
})
