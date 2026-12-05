import { Link, NavLink, useLocation } from 'react-router'
import type { RunStatus } from '@/api/types'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { VersionPicker } from '@/components/VersionPicker'
import { RUN_GLYPH } from '@/lib/format'
import { cn } from '@/lib/utils'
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

/** The disease to explore; its data versions are listed below it (VersionPicker). */
function DiseaseSelector() {
  const { runs, diseaseId, loading, error, setRun } = useRun()
  const empty = !loading && runs.length === 0
  const known = runs.some((r) => r.disease_id === diseaseId)

  return (
    <div className="mb-3">
      <label id="run-label" className="mb-1 block text-[0.68rem] tracking-[0.08em] text-ink-muted">
        DISEASE
      </label>
      <Select
        value={known ? diseaseId! : undefined}
        onValueChange={(d) => {
          const run = runs.find((r) => r.disease_id === d)
          if (!run || run.versions.length === 0) return
          setRun(d, run.default_version ?? run.versions[run.versions.length - 1].version)
        }}
        disabled={loading || empty}
      >
        <SelectTrigger aria-labelledby="run-label" size="sm" className="w-full bg-white text-[0.8rem]">
          <SelectValue placeholder={loading ? 'Loading runs…' : error ? 'Runs unavailable'
                                     : empty ? 'No runs yet' : 'Choose a disease'} />
        </SelectTrigger>
        <SelectContent position="popper" className="min-w-(--radix-select-trigger-width)">
          {runs.map((r) => (
            <SelectItem key={r.disease_id} value={r.disease_id} className="text-[0.8rem]">
              {r.disease_name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

export function Sidebar() {
  const { meta, live } = useRun()
  // While the selected version collects, its live events move the glyphs.
  const agents = live?.agents ?? meta?.agents
  const { search } = useLocation()

  return (
    <nav aria-label="Workflow" className="flex h-full flex-col px-5 pt-6 pb-5">
      <Link to={{ pathname: '/', search }} className="mb-0.5 font-serif text-[1.35rem] leading-tight text-ink">
        AlzGraph
      </Link>
      <p className="mb-3 text-[0.72rem] leading-snug text-ink-muted">
        Graph-based multi-agent discovery of disease mechanisms
      </p>
      <NavLink
        to={{ pathname: '/guide', search }}
        className={({ isActive }) => cn(
          '-mx-2 mb-4 rounded-sm border-l-2 border-transparent px-2 py-[0.3rem] text-[0.84rem] text-primary transition-colors hover:bg-accent',
          isActive && 'border-primary bg-white font-semibold hover:bg-white',
        )}
      >
        How to use →
      </NavLink>

      <DiseaseSelector />
      <VersionPicker />

      {NAV.map((group) => (
        <div key={group.title} className="mb-4">
          <div className="mb-1 text-[0.68rem] font-medium tracking-[0.08em] text-ink-muted">
            {group.title}
          </div>
          <ul>
            {group.items.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={{ pathname: item.to, search }}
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
    </nav>
  )
}
