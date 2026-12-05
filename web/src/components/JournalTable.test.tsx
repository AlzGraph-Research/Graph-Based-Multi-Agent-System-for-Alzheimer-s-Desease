import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { JournalTable } from './JournalTable'

interface Row {
  method: string
  auroc: number
}

const columns = [
  { key: 'method', label: 'Method' },
  { key: 'auroc', label: 'AUROC', num: true, render: (r: Row) => r.auroc.toFixed(2) },
]

describe('JournalTable', () => {
  afterEach(cleanup)

  it('renders the numbered caption and the column headers', () => {
    const { container } = render(
      <JournalTable number={2} caption="Hidden-gene recovery." columns={columns}
                    rows={[{ method: 'rwr', auroc: 0.812 }, { method: 'degree', auroc: 0.79 }]} />,
    )
    const caption = container.querySelector('caption')
    expect(caption?.textContent).toBe('Table 2. Hidden-gene recovery.')
    expect(screen.getByRole('columnheader', { name: 'Method' })).toBeTruthy()
    expect(screen.getByRole('columnheader', { name: 'AUROC' })).toBeTruthy()
    expect(screen.getByText('0.81')).toBeTruthy()
    expect(screen.getByText('degree')).toBeTruthy()
  })

  it('places the caption below the table body', () => {
    const { container } = render(
      <JournalTable number={1} caption="Seeds." columns={columns} rows={[]} />,
    )
    expect(container.querySelector('caption')?.className).toContain('caption-bottom')
  })
})
