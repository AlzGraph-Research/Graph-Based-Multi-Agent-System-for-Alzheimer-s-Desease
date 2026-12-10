import { Search } from 'lucide-react'
import { useEffect, useId, useState, type KeyboardEvent } from 'react'
import { api } from '@/api/client'
import type { DiseaseHit, RunSummary } from '@/api/types'
import { errorText } from '@/api/useApi'
import { cn } from '@/lib/utils'
import { useRun } from '@/state/run'

const DEBOUNCE_MS = 300
const MIN_CHARS = 2

export interface PickedDisease {
  id: string
  name: string
}

/** The search's answer for one query; kept with its query so a stale one is never shown. */
interface Result {
  term: string
  hits: DiseaseHit[]
  error: string | null
}

const normalize = (q: string) => q.split(/\s+/).filter(Boolean).join(' ')

type Badge = 'studied' | 'collecting' | 'new'

const BADGE_CLASS: Record<Badge, string> = {
  studied: 'border-ok/40 bg-ok/5 text-ok',
  collecting: 'border-primary/40 bg-primary/5 text-primary',
  new: 'border-rule text-ink-muted',
}

function badge(runs: RunSummary[], id: string): Badge {
  const run = runs.find((r) => r.disease_id === id)
  if (!run) return 'new'
  if (run.default_version !== null) return 'studied'
  return run.versions.some((m) => m.status === 'queued' || m.status === 'running') ? 'collecting' : 'new'
}

/** A combobox over the Open Targets disease search. Diseases that already have a finished
 *  collection are marked "studied", the others "collecting" or "new". */
export function DiseaseSearch({ onPick, autoFocus = false }: {
  onPick: (d: PickedDisease) => void
  autoFocus?: boolean
}) {
  const { runs } = useRun()
  const id = useId()
  const listId = `${id}-list`
  const [query, setQuery] = useState('')
  const [result, setResult] = useState<Result | null>(null)
  const [active, setActive] = useState(-1)
  const [open, setOpen] = useState(false)

  const term = normalize(query)
  const searchable = term.length >= MIN_CHARS

  useEffect(() => {
    if (!searchable) return
    let current = true
    const t = setTimeout(() => {
      api.get<DiseaseHit[]>(`/diseases/search?q=${encodeURIComponent(term)}`).then(
        (hits) => current && setResult({ term, hits, error: null }),
        (e: unknown) => current && setResult({ term, hits: [], error: errorText(e) }),
      )
    }, DEBOUNCE_MS)
    return () => {
      current = false
      clearTimeout(t)
    }
  }, [term, searchable])

  const answer = searchable && result?.term === term ? result : null
  const hits = answer?.hits ?? []
  const showList = open && hits.length > 0

  const pick = (h: DiseaseHit) => {
    setQuery(h.name)
    setOpen(false)
    setActive(-1)
    onPick({ id: h.id, name: h.name })
  }

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!hits.length) return
      e.preventDefault()
      setOpen(true)
      const step = e.key === 'ArrowDown' ? 1 : -1
      setActive((a) => (a + step + hits.length) % hits.length)
    } else if (e.key === 'Enter') {
      if (showList && active >= 0 && hits[active]) {
        e.preventDefault()
        pick(hits[active])
      }
    } else if (e.key === 'Escape') {
      setOpen(false)
      setActive(-1)
    }
  }

  let status: string | null = null
  if (term.length > 0 && !searchable) status = `Type at least ${MIN_CHARS} letters to search.`
  else if (searchable && !answer) status = 'Searching Open Targets…'
  else if (answer?.error) status = answer.error
  else if (answer && hits.length === 0) status = `No disease in Open Targets matches “${term}”.`

  return (
    <div className="max-w-[44rem]">
      <label htmlFor={`${id}-input`} className="sr-only">
        Search for a disease
      </label>
      <div className="relative">
        <Search aria-hidden="true" strokeWidth={1.75}
                className="pointer-events-none absolute top-1/2 left-4 size-[1.15rem] -translate-y-1/2 text-ink-muted" />
        <input
          id={`${id}-input`}
          type="text"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList && active >= 0 ? `${id}-opt-${active}` : undefined}
          autoComplete="off"
          autoFocus={autoFocus}
          spellCheck={false}
          value={query}
          placeholder="Search for a disease, e.g. Parkinson disease, asthma"
          onChange={(e) => {
            setQuery(e.target.value)
            setActive(-1)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKey}
          className="h-[52px] w-full rounded-sm border-[1.5px] border-[var(--az-rule)] bg-white pr-4 pl-11 text-[1rem] text-ink outline-none placeholder:text-ink-muted/80 focus:border-primary focus-visible:ring-3 focus-visible:ring-primary/15"
        />
        <ul
          id={listId}
          role="listbox"
          aria-label="Matching diseases"
          hidden={!showList}
          className="absolute top-[calc(100%+4px)] right-0 left-0 z-20 max-h-[22rem] overflow-y-auto rounded-sm border-[1.5px] border-[var(--az-rule)] bg-white shadow-[0_6px_18px_rgba(29,29,29,0.08)]"
        >
          {hits.map((h, i) => {
            const b = badge(runs, h.id)
            return (
              <li
                key={h.id}
                id={`${id}-opt-${i}`}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => setActive(i)}
                onClick={() => pick(h)}
                className={cn('min-h-11 cursor-pointer border-b border-rule px-4 py-2.5 last:border-b-0',
                              i === active && 'bg-panel')}
              >
                <div className="flex items-baseline gap-2 text-[0.92rem]">
                  <span className="font-semibold text-ink">{h.name}</span>
                  <span className="text-[0.75rem] text-ink-muted tabular-nums">{h.id}</span>
                  <span className={cn('ml-auto shrink-0 rounded-sm border px-1.5 py-px text-[0.66rem] font-semibold tracking-[0.06em] uppercase',
                                      BADGE_CLASS[b])}>
                    {b}
                  </span>
                </div>
                {h.description && (
                  <p className="mt-0.5 line-clamp-2 text-[0.78rem] leading-snug text-ink-muted">{h.description}</p>
                )}
              </li>
            )
          })}
        </ul>
      </div>
      <p className="mt-1.5 min-h-[1.2rem] text-[0.75rem] text-ink-muted" role="status" aria-live="polite">
        {status ?? (searchable ? `${hits.length} matching disease${hits.length === 1 ? '' : 's'}` : '')}
      </p>
    </div>
  )
}
