import { cleanup, render, renderHook, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it } from 'vitest'
import { RunContext, type RunState } from './run'
import { useDiseaseLink } from './links'

function state(diseaseId: string | null): RunState {
  return { runs: [], diseaseId, version: null, meta: null, loading: false, error: null,
           setRun: () => {}, refresh: async () => {}, live: null }
}

function Probe() {
  const link = useDiseaseLink()
  return <output>{JSON.stringify(link('graph'))}</output>
}

function renderAt(url: string, diseaseId: string | null) {
  render(
    <MemoryRouter initialEntries={[url]}>
      <RunContext.Provider value={state(diseaseId)}><Probe /></RunContext.Provider>
    </MemoryRouter>,
  )
  return JSON.parse(screen.getByRole('status').textContent!)
}

describe('useDiseaseLink', () => {
  afterEach(cleanup)

  it('points to the landing page without a disease', () => {
    expect(renderAt('/guide', null)).toEqual({ pathname: '/', search: '' })
  })

  it('keeps the current ?v= on a disease page', () => {
    expect(renderAt('/disease/D1/reports?v=2', 'D1'))
      .toEqual({ pathname: '/disease/D1/graph', search: '?v=2' })
  })

  it('has no search without ?v= and encodes the id', () => {
    expect(renderAt('/disease/x', 'Orphanet 123/x'))
      .toEqual({ pathname: '/disease/Orphanet%20123%2Fx/graph', search: '' })
  })

  it('returns the same function across re-renders while disease and ?v= are unchanged', () => {
    const wrapper = ({ children }: { children: ReactNode }) => (
      <MemoryRouter initialEntries={['/disease/D1/reports?v=2']}>
        <RunContext.Provider value={state('D1')}>{children}</RunContext.Provider>
      </MemoryRouter>
    )
    const { result, rerender } = renderHook(() => useDiseaseLink(), { wrapper })
    const first = result.current
    rerender()
    expect(result.current).toBe(first)
  })
})
