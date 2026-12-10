import { Link, NavLink } from 'react-router'
import type { RunStatus } from '@/api/types'
import { VersionPicker } from '@/components/VersionPicker'
import { RUN_GLYPH } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useDiseaseLink } from '@/state/links'
import { useRun } from '@/state/run'
import { NAV } from './nav'

function StatusGlyph({ status }: { status: RunStatus | undefined }) {
  const g = RUN_GLYPH[status ?? 'queued'] ?? RUN_GLYPH.queued
  return (
    <span className={cn('ml-auto text-[0.75rem] leading-none', g.className)} title={g.label}>
      <span aria-hidden="true">{g.glyph}</span>
      <span className="sr-only"> ({g.label})</span>
    </span>
  )
}

export function Sidebar() {
  const { runs, diseaseId, meta, live } = useRun()
  const link = useDiseaseLink()
  // While the selected version collects, its live events move the glyphs.
  const agents = live?.agents ?? meta?.agents
  const name = runs.find((r) => r.disease_id === diseaseId)?.disease_name ?? diseaseId

  return (
    <nav aria-label="Disease" className="flex h-full flex-col px-5 pt-3 pb-4">
      <Link to="/" className="-ml-0.5 mb-3 inline-flex min-h-9 items-center self-start text-[0.8rem] font-medium text-primary underline-offset-2 hover:underline">
        ← All diseases
      </Link>
      <div className="mb-4">
        <div className="text-[0.66rem] font-medium tracking-[0.1em] text-ink-muted">DISEASE</div>
        <div className="mt-0.5 font-serif text-[1.375rem] leading-[1.2] font-semibold text-ink">{name}</div>
        <div className="mt-0.5 text-[0.72rem] text-ink-muted tabular-nums">{diseaseId}</div>
      </div>
      <VersionPicker />
      <Link to={link('discover')}
            className="mb-6 flex min-h-11 w-full items-center justify-center rounded-sm bg-primary px-3 text-[0.88rem] font-semibold text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
        Run a new discovery
      </Link>

      {NAV.map((group) => (
        <div key={group.title || group.items[0].sub} className="mb-4">
          {group.title && (
            <div className="mb-1 text-[0.66rem] font-medium tracking-[0.1em] text-ink-muted">
              {group.title}
            </div>
          )}
          <ul>
            {group.items.map((item) => (
              <li key={item.sub}>
                <NavLink
                  to={link(item.sub)}
                  className={({ isActive }) => cn(
                    '-mx-2 flex min-h-9 items-center gap-2 rounded-r-sm border-l-2 border-transparent px-2 py-1 text-[0.85rem] text-ink transition-colors hover:bg-accent',
                    item.agent && 'pl-4',
                    isActive && 'border-primary bg-white font-semibold text-primary hover:bg-white',
                  )}
                >
                  <span>{item.label}</span>
                  {item.agent && <StatusGlyph status={agents?.[item.agent]} />}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}

      <div className="mt-auto border-t border-rule pt-2">
        <Link to="/guide" className="inline-flex min-h-9 items-center text-[0.82rem] text-primary underline-offset-2 hover:underline">
          About &amp; how to use
        </Link>
      </div>
    </nav>
  )
}
