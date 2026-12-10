import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { RunSummary, VersionMeta } from '@/api/types'
import { RunProvider, useRun } from './run'

function version(n: number, status: VersionMeta['status'] = 'done'): VersionMeta {
  return { disease_id: 'D1', disease_name: 'Disease one', version: n, status, agents: {},
           settings: {}, parent: null, changed: {}, trigger: 'seed', created_at: '',
           finished_at: null, counts: null, best_auroc: null, error: null, gates: [] }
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

  it('selects nothing outside a disease', async () => {
    renderAt('/')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('null|null|-'))
  })

  it('reads the disease from the path and ?v=', async () => {
    renderAt('/disease/D2/graph?v=1')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('D2|1|Disease two'))
  })

  it('uses the default version without ?v=', async () => {
    renderAt('/disease/D1/graph')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('D1|2|Disease one'))
  })

  it('falls back to the latest version when none is finished', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify([
      { disease_id: 'D3', disease_name: 'Disease three', default_version: null,
        versions: [{ ...version(1, 'running'), disease_id: 'D3', disease_name: 'Disease three' }] },
    ]))))
    vi.stubGlobal('EventSource', class { addEventListener() {} close() {} onerror = null })
    renderAt('/disease/D3/discover')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('D3|1|Disease three'))
  })

  it('keeps an unknown ?v= with no meta', async () => {
    renderAt('/disease/D1/graph?v=9')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('D1|9|-'))
  })

  it('decodes an encoded disease id', async () => {
    const id = 'Orphanet 123/x'
    const odd = { ...RUNS[1], disease_id: id, disease_name: 'Odd',
                  versions: [{ ...version(1), disease_id: id, disease_name: 'Odd' }] }
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify([...RUNS, odd]))))
    renderAt('/disease/Orphanet%20123%2Fx/reports')
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe(`${id}|1|Odd`))
  })
})

function SetRunProbe({ args }: { args: Parameters<ReturnType<typeof useRun>['setRun']> }) {
  const { setRun } = useRun()
  const { pathname, search } = useLocation()
  const navigate = useNavigate()
  return (
    <>
      <button type="button" onClick={() => setRun(...args)}>go</button>
      <button type="button" onClick={() => void navigate(-1)}>back</button>
      <output data-testid="where">{pathname + search}</output>
    </>
  )
}

describe('RunProvider setRun', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(RUNS))))
  })
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  function renderSetRun(url: string, args: Parameters<ReturnType<typeof useRun>['setRun']>) {
    const router = { initialEntries: ['/start', url], initialIndex: 1 }
    render(
      <MemoryRouter {...router}>
        <RunProvider><SetRunProbe args={args} /></RunProvider>
      </MemoryRouter>,
    )
  }

  it('changes only ?v= for the same disease', async () => {
    renderSetRun('/disease/D1/graph?v=1&x=y', ['D1', 2])
    screen.getByText('go').click()
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/disease/D1/graph?v=2&x=y'))
    screen.getByText('back').click()
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/disease/D1/graph?v=1&x=y'))
  })

  it('replaces the history entry for the same disease when asked', async () => {
    renderSetRun('/disease/D1/graph?v=1', ['D1', 2, { replace: true }])
    screen.getByText('go').click()
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/disease/D1/graph?v=2'))
    screen.getByText('back').click()
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/start'))
  })

  it('opens the reports of another disease with its version', async () => {
    renderSetRun('/disease/D1/graph?v=1', ['D2', 1])
    screen.getByText('go').click()
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/disease/D2/reports?v=1'))
  })
})

class FakeEventSource {
  static instances: FakeEventSource[] = []
  static readonly CLOSED = 2
  readyState = 1
  onerror: ((e: Event) => void) | null = null
  url: string
  private listeners = new Map<string, ((e: MessageEvent) => void)[]>()
  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }
  addEventListener(type: string, fn: (e: MessageEvent) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn])
  }
  close() { this.readyState = FakeEventSource.CLOSED }
  emit(type: string, data: { seq: number; [k: string]: unknown }) {
    const ev = new MessageEvent(type, { data: JSON.stringify(data), lastEventId: String(data.seq) })
    for (const fn of this.listeners.get(type) ?? []) fn(ev)
  }
}

function LiveProbe() {
  const { live, meta } = useRun()
  return <output>{`${meta?.status}|${live?.status ?? '-'}|${live?.agents.opentargets ?? '-'}`}</output>
}

describe('RunProvider live run', () => {
  let runs: RunSummary[]
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    FakeEventSource.instances = []
    runs = [{ disease_id: 'D1', disease_name: 'Disease one', default_version: null,
              versions: [{ ...version(1, 'queued'), trigger: 'user' }] }]
    fetchMock = vi.fn(async () => new Response(JSON.stringify(runs)))
    vi.stubGlobal('fetch', fetchMock)
    vi.stubGlobal('EventSource', FakeEventSource)
  })
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('follows the selected collecting version with one stream and reloads the runs when it ends', async () => {
    render(
      <MemoryRouter initialEntries={['/disease/D1/reports?v=1']}>
        <RunProvider><LiveProbe /></RunProvider>
      </MemoryRouter>,
    )
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('queued|queued|-'))
    // the stream opens in an effect after the render that shows the status
    await waitFor(() => expect(FakeEventSource.instances.map((e) => e.url)).toEqual(['/api/runs/D1/v/1/events']))
    const es = FakeEventSource.instances[0]
    act(() => es.emit('agent', { seq: 1, type: 'agent', agent: 'opentargets', status: 'running',
                                 message: 'collecting', counts: {} }))
    expect(screen.getByRole('status').textContent).toBe('queued|running|running')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    runs = [{ ...runs[0], default_version: 1, versions: [version(1, 'done')] }]
    act(() => es.emit('finished', { seq: 2, type: 'finished', status: 'done', error: null }))
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('done|-|-'))
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(FakeEventSource.instances).toHaveLength(1)
  })

  it('shows the last running agent of a failed run as failed', async () => {
    runs = [{ disease_id: 'D1', disease_name: 'Disease one', default_version: null,
              versions: [{ ...version(1, 'failed'), trigger: 'user' }] }]
    render(
      <MemoryRouter initialEntries={['/disease/D1/reports?v=1']}>
        <RunProvider><LiveProbe /></RunProvider>
      </MemoryRouter>,
    )
    await waitFor(() => expect(FakeEventSource.instances).toHaveLength(1))
    const es = FakeEventSource.instances[0]
    act(() => es.emit('agent', { seq: 1, type: 'agent', agent: 'opentargets', status: 'running',
                                 message: 'collecting', counts: {} }))
    act(() => es.emit('finished', { seq: 2, type: 'finished', status: 'failed',
                                    error: 'interrupted by a server restart' }))
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe('failed|failed|failed'))
  })

  it("polls the runs while another version collects, e.g. the Orchestrator's automatic follow-up", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      runs = [{ disease_id: 'D1', disease_name: 'Disease one', default_version: 1,
                versions: [version(1), { ...version(2, 'running'), trigger: 'auto', parent: 1 }] }]
      render(
        <MemoryRouter initialEntries={['/disease/D1/reports?v=1']}>
          <RunProvider><LiveProbe /></RunProvider>
        </MemoryRouter>,
      )
      await waitFor(() => expect(screen.getByRole('status').textContent).toBe('done|-|-'))
      expect(FakeEventSource.instances).toEqual([]) // the selected version is done: no stream
      expect(fetchMock).toHaveBeenCalledTimes(1)
      runs = [{ ...runs[0], default_version: 2,
                versions: [version(1), { ...version(2), trigger: 'auto', parent: 1 }] }]
      await act(() => vi.advanceTimersByTimeAsync(3000))
      expect(fetchMock).toHaveBeenCalledTimes(2)
      await act(() => vi.advanceTimersByTimeAsync(9000))
      expect(fetchMock).toHaveBeenCalledTimes(2) // nothing collects any more: polling stopped
    } finally {
      vi.useRealTimers()
    }
  })
})
