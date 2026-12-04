import { fmt } from '@/lib/format'

export interface Stat {
  label: string
  value: string | number | null
}

/** A row of headline figures: large tabular numbers over small sans labels. */
export function StatRow({ items }: { items: Stat[] }) {
  return (
    <dl className="my-6 flex flex-wrap border-y border-rule">
      {items.map((s) => (
        // dt must precede dd in the markup; flex-col-reverse puts the figure on top.
        <div key={s.label}
             className="flex min-w-[8.5rem] flex-1 flex-col-reverse border-r border-rule px-4 py-3 first:pl-0 last:border-r-0">
          <dt className="mt-0.5 text-[0.72rem] text-ink-muted">{s.label}</dt>
          <dd className="font-serif text-[1.6rem] leading-tight tabular-nums text-ink">{fmt(s.value)}</dd>
        </div>
      ))}
    </dl>
  )
}
