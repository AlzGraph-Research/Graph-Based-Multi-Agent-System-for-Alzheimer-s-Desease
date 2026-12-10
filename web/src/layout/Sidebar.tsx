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
    <nav aria-label="Disease" className="flex h-full flex-col px-5 pt-6 pb-5">
      <Link to="/" className="mb-4 text-[0.84rem] text-primary underline-offset-2 hover:underline">
        ← All diseases
      </Link>
      <div className="mb-3">
        <div className="text-[0.68rem] tracking-[0.08em] text-ink-muted">DISEASE</div>
        <div className="font-serif text-[1.25rem] leading-tight text-ink">{name}</div>
        <div className="text-[0.72rem] text-ink-muted">{diseaseId}</div>
      </div>
      <VersionPicker />
      <Link to={link('discover')}
            className="mb-5 inline-flex h-9 items-center justify-center rounded-sm bg-primary px-3 text-[0.84rem] font-medium text-primary-foreground hover:opacity-90">
        Run a new discovery
      </Link>

      {NAV.map((group) => (
        <div key={group.title || group.items[0].sub} className="mb-4">
          {group.title && (
            <div className="mb-1 text-[0.68rem] font-medium tracking-[0.08em] text-ink-muted">
              {group.title}
            </div>
          )}
          <ul>
            {group.items.map((item) => (
              <li key={item.sub}>
                <NavLink
                  to={link(item.sub)}
                  className={({ isActive }) => cn(
                    '-mx-2 flex items-center gap-2 rounded-sm border-l-2 border-transparent px-2 py-[0.3rem] text-[0.84rem] text-ink transition-colors hover:bg-accent',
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

      <Link to="/guide" className="mt-auto text-[0.84rem] text-primary underline-offset-2 hover:underline">
        About &amp; how to use
      </Link>
    </nav>
  )
}
