import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, expect, it } from 'vitest'
import { DiseaseIndex } from './DiseaseIndex'

function Where() {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

afterEach(cleanup)

it('redirects the disease root to its reports and keeps ?v=', () => {
  render(
    <MemoryRouter initialEntries={['/disease/D1?v=1']}>
      <Routes>
        <Route path="/disease/:diseaseId">
          <Route index element={<DiseaseIndex />} />
          <Route path="reports" element={<Where />} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
  expect(screen.getByTestId('where').textContent).toBe('/disease/D1/reports?v=1')
})
