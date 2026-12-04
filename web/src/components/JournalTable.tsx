import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

export interface Column<T> {
  key: string
  label: string
  num?: boolean // right-aligned, tabular figures
  render?: (row: T, index: number) => ReactNode
}

/** A journal-style table (booktabs rules) with its "Table N." caption below it. */
export function JournalTable<T extends object>({ number, caption, columns, rows, rowKey, className }: {
  number: number
  caption: ReactNode
  columns: Column<T>[]
  rows: T[]
  rowKey?: (row: T, index: number) => string
  className?: string
}) {
  return (
    <table className={cn('journal-table', className)}>
      <caption className="caption caption-bottom text-left">
        <b>Table {number}.</b> {caption}
      </caption>
      <thead>
        <tr>
          {columns.map((c) => (
            <th key={c.key} scope="col" className={c.num ? 'num' : undefined}>{c.label}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, i) => (
          <tr key={rowKey ? rowKey(row, i) : i}>
            {columns.map((c) => (
              <td key={c.key} className={c.num ? 'num' : undefined}>
                {c.render ? c.render(row, i) : String((row as Record<string, unknown>)[c.key] ?? '–')}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
