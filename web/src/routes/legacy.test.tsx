import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LegacyRedirect, LegacyReportRedirect } from './legacy'

function Where() {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/collect/:agent" element={<LegacyRedirect sub="data" />} />
        <Route path="/graph" element={<LegacyRedirect sub="graph" />} />
        <Route path="/reports" element={<LegacyRedirect sub="reports" />} />
        <Route path="/reports/:discoveryId" element={<LegacyReportRedirect />} />
        <Route path="*" element={null} />
      </Routes>
      <Where />
    </MemoryRouter>,
  )
}

const where = () => screen.getByTestId('where').textContent

describe('legacy redirects', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('moves /collect/:agent?d=&v= under the disease', () => {
    renderAt('/collect/string?d=D1&v=2')
    expect(where()).toBe('/disease/D1/data/string?v=2')
  })

  it('moves /graph?d= without a version', () => {
    renderAt('/graph?d=D1')
    expect(where()).toBe('/disease/D1/graph')
  })

  it('encodes the disease id', () => {
    renderAt('/graph?d=Orphanet%20123%2Fx')
    expect(where()).toBe('/disease/Orphanet%20123%2Fx/graph')
  })

  it('goes to the landing page without ?d=', () => {
    renderAt('/reports')
    expect(where()).toBe('/')
  })

  it('looks up the disease and version of an old report link', async () => {
    vi.stubGlobal('fetch', vi.fn(async () =>
      new Response(JSON.stringify({ disease_id: 'D2', version: 1 }))))
    renderAt('/reports/abc')
    await vi.waitFor(() => expect(where()).toBe('/disease/D2/reports/abc?v=1'))
  })

  it('goes to the landing page when the report cannot be loaded', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 404 })))
    renderAt('/reports/abc')
    await vi.waitFor(() => expect(where()).toBe('/'))
  })
})
