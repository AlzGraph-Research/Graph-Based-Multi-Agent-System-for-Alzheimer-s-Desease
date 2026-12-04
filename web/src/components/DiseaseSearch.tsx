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

function badge(runs: RunSummary[], id: string): 'ready' | 'collecting' | null {
  const run = runs.find((r) => r.disease_id === id)
  if (!run) return null
  if (run.default_version !== null) return 'ready'
  return run.versions.some((m) => m.status === 'queued' || m.status === 'running') ? 'collecting' : null
}

/** A combobox over the Open Targets disease search. Diseases that already have a finished
 *  collection are marked "ready". */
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
    <div className="relative max-w-[44rem]">
      <label htmlFor={`${id}-input`} className="mb-1 block text-[0.88rem] font-medium">
        Search for a disease
      </label>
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
        placeholder="e.g. Parkinson disease, asthma, type 2 diabetes"
        onChange={(e) => {
          setQuery(e.target.value)
          setActive(-1)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKey}
        className="h-10 w-full rounded-sm border border-input bg-white px-3 text-[0.92rem] outline-none focus:border-primary"
      />
      <p className="mt-1 min-h-[1.2rem] text-[0.75rem] text-ink-muted" role="status" aria-live="polite">
        {status ?? (searchable ? `${hits.length} matching disease${hits.length === 1 ? '' : 's'}` : '')}
      </p>
      <ul
        id={listId}
        role="listbox"
        aria-label="Matching diseases"
        hidden={!showList}
        className="absolute top-[4.4rem] right-0 left-0 z-20 max-h-[22rem] overflow-y-auto rounded-sm border border-rule bg-white shadow-md"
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
              className={cn('cursor-pointer border-b border-rule px-3 py-2 last:border-b-0',
                            i === active && 'bg-panel')}
            >
              <div className="flex items-baseline gap-2 text-[0.88rem]">
                <span className="font-semibold text-ink">{h.name}</span>
                <span className="text-[0.75rem] text-ink-muted">{h.id}</span>
                {b && (
                  <span className={cn('ml-auto rounded-sm border px-1.5 text-[0.7rem] font-medium',
                                      b === 'ready' ? 'border-ok text-ok' : 'border-rule text-ink-muted')}>
                    {b}
                  </span>
                )}
              </div>
              {h.description && (
                <p className="mt-0.5 line-clamp-2 text-[0.78rem] leading-snug text-ink-muted">{h.description}</p>
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
