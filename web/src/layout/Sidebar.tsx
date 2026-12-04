import { Link, NavLink, useLocation } from 'react-router'
import type { RunStatus } from '@/api/types'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { cn } from '@/lib/utils'
import { useRun } from '@/state/run'
import { NAV } from './nav'

const GLYPH: Record<RunStatus, { glyph: string; label: string; className: string }> = {
  done: { glyph: '●', label: 'done', className: 'text-ok' },
  running: { glyph: '◐', label: 'running', className: 'text-primary' },
  queued: { glyph: '○', label: 'waiting', className: 'text-ink-muted' },
  failed: { glyph: '✕', label: 'failed', className: 'text-destructive' },
}

function StatusGlyph({ status }: { status: RunStatus | undefined }) {
  const g = GLYPH[status ?? 'queued'] ?? GLYPH.queued
  return (
    <span className={cn('ml-auto text-[0.75rem] leading-none', g.className)} title={g.label}>
      <span aria-hidden="true">{g.glyph}</span>
      <span className="sr-only"> ({g.label})</span>
    </span>
  )
}

function RunSelector() {
  const { runs, diseaseId, version, loading, error, setRun, live } = useRun()
  const value = diseaseId && version !== null ? `${diseaseId}|${version}` : undefined
  const empty = !loading && runs.length === 0

  return (
    <div className="mb-5">
      <label id="run-label" className="mb-1 block text-[0.68rem] tracking-[0.08em] text-ink-muted">
        DISEASE · DATA VERSION
      </label>
      <Select
        value={value}
        onValueChange={(v) => {
          const i = v.lastIndexOf('|')
          setRun(v.slice(0, i), Number(v.slice(i + 1)))
        }}
        disabled={loading || empty}
      >
        <SelectTrigger aria-labelledby="run-label" size="sm" className="w-full bg-white text-[0.8rem]">
          <SelectValue placeholder={loading ? 'Loading runs…' : error ? 'Runs unavailable'
                                     : empty ? 'No runs yet' : 'Choose a run'} />
        </SelectTrigger>
        <SelectContent position="popper" className="min-w-(--radix-select-trigger-width)">
          {runs.map((r) => (
            <SelectGroup key={r.disease_id}>
              {runs.length > 1 && <SelectLabel>{r.disease_name}</SelectLabel>}
              {[...r.versions].reverse().map((m) => {
                // the selected version's live events are newer than the listed meta
                const selected = m.disease_id === diseaseId && m.version === version
                const status = selected && live ? live.status : m.status
                return (
                  <SelectItem key={m.version} value={`${r.disease_id}|${m.version}`}
                              className="text-[0.8rem]">
                    {r.disease_name} v{m.version}
                    {status !== 'done' && (
                      <span className="text-ink-muted"> · {GLYPH[status]?.label ?? status}</span>
                    )}
                  </SelectItem>
                )
              })}
            </SelectGroup>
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
      <p className="mb-5 text-[0.72rem] leading-snug text-ink-muted">
        Graph-based multi-agent discovery of disease mechanisms
      </p>

      <RunSelector />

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
