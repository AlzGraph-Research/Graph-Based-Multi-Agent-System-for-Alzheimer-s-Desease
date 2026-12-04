import type { NodeKind } from '@/api/types'
import { NODE_COLOURS } from '@/lib/colours'

const LABELS: Record<NodeKind, string> = {
  seed: 'Seed gene (known disease gene)',
  novel: 'Novel candidate gene',
  gene: 'Other gene',
  pathway: 'Pathway',
  disease: 'Disease',
}

/** The node colour key, and the edge styles when `edges` is set. */
export function GraphLegend({ kinds, edges = false }: { kinds: NodeKind[]; edges?: boolean }) {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-[0.75rem] text-ink-muted" aria-label="Legend">
      {kinds.map((k) => (
        <li key={k} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={k === 'pathway' ? 'h-2.5 w-3 rounded-[2px]' : 'size-2.5 rounded-full'}
                style={{ background: NODE_COLOURS[k] }} />
          {LABELS[k]}
        </li>
      ))}
      {edges && (
        <>
          <li className="flex items-center gap-1.5">
            <span aria-hidden="true" className="w-5 border-t border-[#cfc9bc]" />
            Protein–protein interaction (STRING)
          </li>
          <li className="flex items-center gap-1.5">
            <span aria-hidden="true" className="w-5 border-t border-dashed border-[#5b8a3c]" />
            Pathway membership
          </li>
        </>
      )}
    </ul>
  )
}
