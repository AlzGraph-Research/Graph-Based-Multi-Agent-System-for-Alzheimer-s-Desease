import type { TraceEvent } from '@/api/types'
import { ACTIONS } from '@/lib/format'
import { cn } from '@/lib/utils'

/** Readable names of the agent steps (agents/graph.py); unknown steps show as they are. */
const STEP_NAMES: Record<string, string> = {
  guard: 'Check the question',
  plan: 'Plan',
  run_tools: 'Run tools',
  gate: 'Quality gate',
  decide: 'Orchestrator decision',
  hypothesize: 'Hypothesis agent',
  critique: 'Critic',
  compose: 'Write the answer',
  finish: 'Finish',
}

const KINDS: Record<string, { icon: string; label: string }> = {
  llm: { icon: '✎', label: 'language model' },
  tool: { icon: '⚙', label: 'tool' },
  gate: { icon: '◇', label: 'gate' },
  decision: { icon: '➜', label: 'decision' },
  verdict: { icon: '✓', label: 'verdict' },
  budget: { icon: '⏱', label: 'budget' },
  error: { icon: '!', label: 'issue' },
}

function summary(e: TraceEvent): { text: string; tone?: 'bad' } | null {
  const d = e.detail
  switch (e.kind) {
    case 'gate': {
      const passed = d.passed === true
      return { text: `${passed ? 'passed' : 'failed'}${d.message ? `: ${String(d.message)}` : ''}`,
               tone: passed ? undefined : 'bad' }
    }
    case 'decision': {
      const action = String(d.action)
      return { text: `${ACTIONS[action] ?? action}${d.reason ? `. ${String(d.reason)}` : ''}` }
    }
    case 'verdict':
      return { text: `${String(d.gene)}: ${String(d.verdict).replace(/_/g, ' ')}` }
    case 'tool':
      return d.tool ? { text: String(d.tool) } : null
    case 'error':
      return { text: String(d.error ?? d.reason ?? d.note ?? 'a step was skipped'), tone: 'bad' }
    default:
      return null
  }
}

/** What the agents did to answer one question: one row per trace event, grouped by step. */
export function TraceTimeline({ trace }: { trace: TraceEvent[] }) {
  if (trace.length === 0) {
    return <p className="text-[0.82rem] text-ink-muted">No steps were recorded.</p>
  }
  return (
    <ol className="border-y border-rule text-[0.82rem]" aria-label="How the agents worked">
      {trace.map((e, i) => {
        const kind = KINDS[e.kind] ?? { icon: '·', label: e.kind }
        const s = summary(e)
        const first = i === 0 || trace[i - 1].step !== e.step
        return (
          <li key={i} data-step={e.step} data-kind={e.kind}
              className={cn('grid grid-cols-[9rem_1fr_4rem] gap-x-3 px-1 py-1.5',
                            first ? 'border-t border-rule first:border-t-0' : '')}>
            <span className={cn('font-medium', !first && 'text-transparent select-none')}
                  aria-hidden={!first}>
              {STEP_NAMES[e.step] ?? e.step}
            </span>
            <div>
              <span className="text-ink-muted">
                <span aria-hidden="true">{kind.icon} </span>{kind.label}
              </span>
              {s && <span className={cn('ml-2', s.tone === 'bad' && 'text-destructive')}>{s.text}</span>}
              <details className="mt-0.5">
                <summary className="cursor-pointer text-[0.74rem] text-ink-muted">Details</summary>
                <pre className="mt-1 overflow-x-auto bg-panel p-2 text-[0.72rem] leading-snug">
                  {JSON.stringify(e.detail, null, 2)}
                </pre>
              </details>
            </div>
            <span className="text-right text-ink-muted tabular-nums">{Math.round(e.ms)} ms</span>
          </li>
        )
      })}
    </ol>
  )
}
