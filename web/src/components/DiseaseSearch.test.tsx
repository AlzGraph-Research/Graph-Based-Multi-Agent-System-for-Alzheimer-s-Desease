import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { VersionMeta } from '@/api/types'
import { RunContext, type RunState } from '@/state/run'
import { DiseaseSearch } from './DiseaseSearch'

const meta: VersionMeta = {
  disease_id: 'MONDO_0004975', disease_name: 'Alzheimer disease', version: 1, status: 'done',
  agents: {}, settings: {}, parent: null, changed: {}, trigger: 'seed', created_at: '',
  finished_at: '', counts: null, best_auroc: null, error: null, gates: [],
}

const run: RunState = {
  runs: [{ disease_id: meta.disease_id, disease_name: meta.disease_name, default_version: 1,
           versions: [meta] }],
  diseaseId: meta.disease_id, version: 1, meta, loading: false, error: null,
  setRun: () => {}, refresh: async () => {}, live: null,
}

const HITS = [
  { id: 'MONDO_0004975', name: 'Alzheimer disease', description: 'A dementia.' },
  { id: 'EFO_1001870', name: 'late-onset Alzheimers disease', description: '' },
]

function renderSearch(onPick = vi.fn()) {
  render(
    <RunContext.Provider value={run}>
      <DiseaseSearch onPick={onPick} />
    </RunContext.Provider>,
  )
  return onPick
}

describe('DiseaseSearch', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn(async (url: string) => {
      if (url.startsWith('/api/diseases/search?q=down')) {
        return new Response(JSON.stringify({ detail: 'Open Targets could not be reached.' }),
                            { status: 502 })
      }
      if (url.startsWith('/api/diseases/search')) return new Response(JSON.stringify(HITS))
      return new Response('{}', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('marks a returned id that is already in /api/runs as studied, the others as new', async () => {
    renderSearch()
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'alzheimer' } })
    const options = await screen.findAllByRole('option')
    expect(options).toHaveLength(2)
    expect(options[0].textContent).toContain('Alzheimer disease')
    expect(options[0].textContent).toContain('MONDO_0004975')
    expect(options[0].textContent).toContain('studied')
    expect(options[1].textContent).not.toContain('studied')
    expect(options[1].textContent).toContain('new')
  })

  it('waits 300 ms after the last keystroke and sends one request', async () => {
    vi.useFakeTimers()
    renderSearch()
    const box = screen.getByRole('combobox')
    fireEvent.change(box, { target: { value: 'alz' } })
    await act(async () => { vi.advanceTimersByTime(200) })
    fireEvent.change(box, { target: { value: 'alzheimer' } })
    await act(async () => { vi.advanceTimersByTime(299) })
    expect(fetchMock).not.toHaveBeenCalled()
    await act(async () => { vi.advanceTimersByTime(1) })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0][0]).toBe('/api/diseases/search?q=alzheimer')
  })

  it('picks the highlighted disease with the arrow keys and Enter', async () => {
    const onPick = renderSearch()
    const box = screen.getByRole('combobox')
    fireEvent.change(box, { target: { value: 'alzheimer' } })
    await screen.findAllByRole('option')
    fireEvent.keyDown(box, { key: 'ArrowDown' })
    fireEvent.keyDown(box, { key: 'ArrowDown' })
    expect(screen.getAllByRole('option')[1].getAttribute('aria-selected')).toBe('true')
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(onPick).toHaveBeenCalledWith({ id: 'EFO_1001870', name: 'late-onset Alzheimers disease' })
  })

  it('asks for more letters and sends nothing for a one-letter query', async () => {
    renderSearch()
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'a' } })
    expect(await screen.findByText(/at least 2 letters/)).toBeTruthy()
    await new Promise((r) => setTimeout(r, 350))
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('shows the backend detail calmly when the search is down', async () => {
    renderSearch()
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'down' } })
    await waitFor(() => expect(screen.getByText('Open Targets could not be reached.')).toBeTruthy())
    expect(screen.queryByRole('alert')).toBeNull()
  })
})
