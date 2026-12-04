import type { DiscoveryEvent, FinishedEvent, StepEvent } from '@/api/types'
import { cn } from '@/lib/utils'

type State = 'waiting' | 'running' | 'done' | 'failed' | 'skipped' | 'stopped'

const GLYPH: Record<State, string> = {
  waiting: '○', running: '◐', done: '●', failed: '✕', skipped: '–', stopped: '◑',
}

/** The steps of discovery/flow.py, in order. "decide" only happens when a gate fails. */
const STEPS: { step: string; label: string; doing: string }[] = [
  { step: 'candidates', label: 'Rank candidate genes',
    doing: 'Ranking the genes near the seed genes with the chosen method.' },
  { step: 'gates', label: 'Check the ranking',
    doing: 'Two quality gates test the ranking and the evidence behind it.' },
  { step: 'decide', label: 'Orchestrator decision',
    doing: 'A gate failed; the Orchestrator agent decides how to continue.' },
  { step: 'hypotheses', label: 'Write and review hypotheses',
    doing: 'The Hypothesis agent writes a cited card per candidate; the Critic checks every citation.' },
  { step: 'abstract', label: 'Write the abstract',
    doing: 'The Orchestrator summarises the accepted hypotheses.' },
]

const ACTIONS: Record<string, string> = {
  accept: 'keep the ranking',
  rerank_degree_normalised: 'rerank with degree-normalised RWR',
  exclude_hubs: 'exclude hub genes',
  fetch_more_literature: 'fetch more literature',
  answer_with_caveat: 'continue with a caveat',
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

function doneText(step: string, d: Record<string, unknown>): string {
  switch (step) {
    case 'candidates': return `${plural(Number(d.n_candidates ?? 0), 'candidate')} found.`
    case 'gates': return d.passed ? 'Both gates passed.' : 'A gate failed.'
    case 'decide': return `Decision: ${ACTIONS[String(d.action)] ?? String(d.action)}.`
      + (d.reason ? ` ${String(d.reason)}` : '')
    case 'hypotheses': return `${plural(Number(d.accepted ?? 0), 'card')} accepted by the Critic`
      + `, ${Number(d.dropped ?? 0)} dropped.`
    case 'abstract': {
      const n = Array.isArray(d.cited_pmids) ? d.cited_pmids.length : 0
      return `Done, citing ${plural(n, 'paper')}.`
    }
    default: return 'Done.'
  }
}

/** Live progress of one discovery, built from its step and finished events. */
export function ProgressTimeline({ events }: { events: DiscoveryEvent[] }) {
  const last = new Map<string, StepEvent>()
  for (const e of events) if (e.type === 'step') last.set(e.step, e)
  const finished = events.find((e): e is FinishedEvent => e.type === 'finished')

  const rows = STEPS.filter((s) => s.step !== 'decide' || last.has('decide')).map((s) => {
    const e = last.get(s.step)
    let state: State = e ? (e.status === 'done' ? 'done' : 'running') : 'waiting'
    // Still running at the end: a failed job failed here; a done job stopped at the budget limit.
    if (finished && state === 'running') state = finished.status === 'done' ? 'stopped' : 'failed'
    if (finished && state === 'waiting') state = 'skipped'
    const text = state === 'done' ? doneText(s.step, e!.detail)
      : state === 'running' ? s.doing
      : state === 'failed' ? 'Stopped here.'
      : state === 'stopped' ? 'Stopped at the budget limit.'
      : state === 'skipped' ? 'Not needed.' : ''
    return { ...s, state, text }
  })
  const report: State = !finished ? 'waiting' : finished.status === 'done' ? 'done' : 'failed'

  return (
    <ol className="border-y border-rule text-[0.88rem]" aria-label="Discovery progress">
      {[...rows, { step: 'report', label: 'Build the report', state: report,
                   text: report === 'done' ? 'The report is ready.'
                     : report === 'failed' ? (finished?.error ?? 'The discovery failed.') : '' }]
        .map((r) => (
          <li key={r.step} data-state={r.state}
              className="grid grid-cols-[1.5rem_13rem_1fr] items-baseline gap-x-2 border-b border-rule py-2.5 last:border-b-0">
            <span aria-hidden="true"
                  className={cn('text-center', r.state === 'done' && 'text-ok',
                                r.state === 'running' && 'animate-pulse text-primary',
                                r.state === 'failed' && 'text-destructive',
                                (r.state === 'waiting' || r.state === 'skipped' || r.state === 'stopped') && 'text-ink-muted')}>
              {GLYPH[r.state]}
            </span>
            <span className={cn('font-medium', r.state === 'waiting' || r.state === 'skipped' ? 'text-ink-muted' : 'text-ink')}>
              {r.label}
              <span className="sr-only"> ({r.state})</span>
            </span>
            <span className={cn('text-[0.82rem]', r.state === 'failed' ? 'text-destructive' : 'text-ink-muted')}>
              {r.text}
            </span>
          </li>
        ))}
    </ol>
  )
}
