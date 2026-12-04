import { useContext, useEffect, useState } from 'react'
import { api } from '@/api/client'
import {
  AGENTS, STAGES, type AgentEvent, type AgentName, type ChildEvent, type CollectEvent,
  type DecisionEvent, type GateEvent, type NoteEvent, type QueueRow, type RunFinishedEvent,
  type RunStatus, type StageEvent, type StageName,
} from '@/api/types'
import { useApi } from '@/api/useApi'
import { Notice } from '@/components/Notice'
import { fmt, SETTING_LABEL, settingValue } from '@/lib/format'
import { cn } from '@/lib/utils'
import { RunContext } from '@/state/run'

const QUEUE_POLL_MS = 5000

type State = 'waiting' | 'running' | 'done' | 'failed'

const GLYPH: Record<State, string> = { waiting: '○', running: '◐', done: '●', failed: '✕' }

const AGENT_LABEL: Record<AgentName, string> = {
  opentargets: 'Open Targets', string: 'STRING', pathways: 'Pathways', pubmed: 'PubMed',
}

const STAGE_LABEL: Record<StageName, string> = {
  graph: 'Merge into graph', ranking: 'Rank candidates', evaluation: 'Evaluate',
  evidence: 'Fetch evidence', snapshot: 'Package snapshot',
}

const GATE_LABEL: Record<string, string> = {
  enough_seeds: 'Seed genes', ppi_density: 'Network density',
  pathway_coverage: 'Pathway coverage', literature_coverage: 'Literature coverage',
}

/** Short labels of the agents' count keys (pipeline/collect.py _agent_counts). */
const COUNT_LABEL: Record<string, string> = {
  nodes: 'proteins', edges: 'interactions', memberships: 'memberships',
  reactome_pathways: 'Reactome pathways', reactome_memberships: 'Reactome memberships',
  kegg_pathways: 'KEGG pathways', kegg_memberships: 'KEGG memberships',
  kegg_disease_maps_excluded: 'KEGG disease maps excluded',
  kegg_overview_maps_excluded: 'KEGG overview maps excluded',
  genes_without_pathways: 'without pathway', with_comentions: 'co-mentioned',
  disease_papers: 'disease papers',
}

const toState = (s: RunStatus | StageEvent['status'] | undefined): State =>
  s === 'done' ? 'done' : s === 'running' ? 'running' : s === 'failed' ? 'failed' : 'waiting'

/** `{associations: 4100, seeds: 120}` -> ["associations 4,100", "seeds 120"] */
function countPairs(counts: Record<string, number | null>): string[] {
  return Object.entries(counts)
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([k, v]) => `${COUNT_LABEL[k] ?? k.replaceAll('_', ' ')} ${fmt(v)}`)
}

/** The 1-based place of a version in the collection queue, polled while it waits. */
function useQueuePosition(diseaseId: string, version: number, waiting: boolean): number | null {
  const [position, setPosition] = useState<number | null>(null)
  useEffect(() => {
    if (!waiting) return
    let live = true
    const poll = () => api.get<QueueRow[]>('/queue').then(
      (rows) => {
        const row = rows.find((r) => r.disease_id === diseaseId && r.version === version)
        if (live) setPosition(row && row.status === 'queued' && row.position > 0 ? row.position : null)
      },
      () => {}, // the position is a hint; a failed poll just keeps the last one
    )
    void poll()
    const t = setInterval(() => void poll(), QUEUE_POLL_MS)
    return () => {
      live = false
      clearInterval(t)
    }
  }, [diseaseId, version, waiting])
  return waiting ? position : null
}

function Row({ state, label, text, extra }: {
  state: State
  label: string
  text: string
  extra?: string[]
}) {
  return (
    <li data-state={state}
        className="grid grid-cols-[1.5rem_11rem_1fr] items-baseline gap-x-2 border-b border-rule py-2.5 last:border-b-0">
      <span aria-hidden="true"
            className={cn('text-center', state === 'done' && 'text-ok',
                          state === 'running' && 'animate-pulse text-primary',
                          state === 'failed' && 'text-destructive',
                          state === 'waiting' && 'text-ink-muted')}>
        {GLYPH[state]}
      </span>
      <span className={cn('font-medium', state === 'waiting' ? 'text-ink-muted' : 'text-ink')}>
        {label}
        <span className="sr-only"> ({state})</span>
      </span>
      <span className={cn('text-[0.82rem]', state === 'failed' ? 'text-destructive' : 'text-ink-muted')}>
        {text}
        {extra && extra.length > 0 && (
          <span className="mt-0.5 flex flex-wrap gap-x-3 text-[0.75rem] tabular-nums text-ink">
            {extra.map((p) => <span key={p}>{p}</span>)}
          </span>
        )}
      </span>
    </li>
  )
}

type OrchestratorEvent = DecisionEvent | NoteEvent | ChildEvent

const isOrchestrator = (e: CollectEvent): e is OrchestratorEvent =>
  e.type === 'decision' || e.type === 'note' || e.type === 'child'

/** "asked STRING for more (Partners per seed 10 → 20)" from a decision and the settings of
 *  the version it was made on (the old values; left out when unknown). */
function decisionText(e: DecisionEvent, settings: Record<string, unknown> | undefined): string {
  if (e.action === 'accept') return 'kept the data as collected'
  if (e.action !== 'fetch_more') return 'made no decision'
  const changes = Object.entries(e.params ?? {}).map(([k, v]) => {
    const from = settings?.[k]
    return `${SETTING_LABEL[k] ?? k} ${from === undefined ? '' : `${settingValue(from)} `}→ ${settingValue(v)}`
  })
  const who = e.agent ? AGENT_LABEL[e.agent] ?? e.agent : 'an agent'
  return `asked ${who} for more${changes.length ? ` (${changes.join(', ')})` : ''}`
}

/** The Orchestrator's automatic round after the collection, in order: its decision (and
 *  whether it was applied), notes on why no round ran, and the version it started, which
 *  can be opened from here. Nothing when the run has no such events. */
function OrchestratorLog({ events, diseaseId, version }: {
  events: CollectEvent[]
  diseaseId: string
  version: number
}) {
  const run = useContext(RunContext)
  const rows = events.filter(isOrchestrator)
  if (rows.length === 0) return null
  const settings = run?.runs.find((r) => r.disease_id === diseaseId)
    ?.versions.find((m) => m.version === version)?.settings
  return (
    <section className="mt-5">
      <h3 className="mb-1 text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">ORCHESTRATOR</h3>
      <ul aria-label="Orchestrator decisions" className="border-y border-rule text-[0.85rem]">
        {rows.map((e) => (
          <li key={e.seq} className="border-b border-rule py-2 last:border-b-0">
            {e.type === 'decision' && (
              <span className="text-ink">
                <span className="font-medium">Orchestrator:</span>{' '}
                {decisionText(e, settings)}
                {!e.accepted && e.action && ', not applied'}
                {e.reason && <span className="text-ink-muted"> — {e.reason}</span>}
              </span>
            )}
            {e.type === 'note' && <span className="text-[0.82rem] text-ink-muted">{e.message}</span>}
            {e.type === 'child' && (
              <span className="text-ink">
                Started version v{e.version} (automatic).{' '}
                {run && (
                  <button type="button" onClick={() => run.setRun(diseaseId, e.version)}
                          className="text-primary underline-offset-2 hover:underline">
                    Open v{e.version}
                  </button>
                )}
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

/** The Orchestrator's decisions of a finished version, loaded once from its stored events
 *  (GET /api/runs/{did}/v/{n}/trace). Nothing while loading, on an error or without any. */
export function VersionTrace({ diseaseId, version }: { diseaseId: string; version: number }) {
  const { data } = useApi<CollectEvent[]>(
    `/runs/${encodeURIComponent(diseaseId)}/v/${version}/trace`)
  if (!Array.isArray(data)) return null
  return <OrchestratorLog events={data} diseaseId={diseaseId} version={version} />
}

/** Live progress of one collection run: the four agents, the pipeline stages after them and
 *  the data-sufficiency gates, built from the run's events. */
export function RunProgress({ events, status, diseaseId, version }: {
  events: CollectEvent[]
  status: RunStatus
  diseaseId: string
  version: number
}) {
  const agents = new Map<AgentName, AgentEvent>()
  const stages = new Map<StageName, StageEvent>()
  // one row per gate: a gate reported again (e.g. after a reconnect) keeps its latest result
  const gateByName = new Map<string, GateEvent>()
  let finished: RunFinishedEvent | undefined
  for (const e of events) {
    if (e.type === 'agent') agents.set(e.agent, e)
    else if (e.type === 'stage') stages.set(e.stage, e)
    else if (e.type === 'gate') gateByName.set(e.name, e)
    else if (e.type === 'finished') finished = e
  }
  const gates = [...gateByName.values()]
  const waiting = status === 'queued' && events.length === 0
  const position = useQueuePosition(diseaseId, version, waiting)

  const passed = gates.filter((g) => g.passed).length
  const error = finished?.status === 'failed' ? finished.error : null

  return (
    <div className="max-w-[44rem]">
      {waiting && (
        <Notice className="mb-4">
          {position !== null ? `Position ${position} in the queue` : 'Waiting in the queue'}.{' '}
          The agents start when the runs before this one have finished.
        </Notice>
      )}
      <h3 className="mb-1 text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">AGENTS</h3>
      <ol className="border-y border-rule text-[0.88rem]" aria-label="Agent progress">
        {AGENTS.map((a) => {
          const e = agents.get(a)
          const state = toState(e?.status)
          return <Row key={a} state={state} label={AGENT_LABEL[a]}
                      text={e ? e.message : 'Waiting for its turn.'}
                      extra={state === 'done' && e ? countPairs(e.counts) : undefined} />
        })}
      </ol>
      <h3 className="mt-5 mb-1 text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">
        BUILDING THE VERSION
      </h3>
      <ol className="border-y border-rule text-[0.88rem]" aria-label="Pipeline progress">
        {STAGES.map((s) => {
          const e = stages.get(s)
          return <Row key={s} state={toState(e?.status)} label={STAGE_LABEL[s]} text={e?.message ?? ''} />
        })}
      </ol>
      {gates.length > 0 && (
        <section className="mt-5" aria-label="Data gates">
          <h3 className="mb-1 text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">DATA GATES</h3>
          <p className="mb-2 text-[0.82rem] text-ink-muted">
            {passed} of {gates.length} data gates pass. A failing gate does not stop the run: it
            shows where an agent could fetch more data later.
          </p>
          <ul className="border-y border-rule text-[0.85rem]">
            {gates.map((g) => (
              <li key={g.name} className="grid grid-cols-[1.5rem_11rem_1fr] items-baseline gap-x-2 border-b border-rule py-2 last:border-b-0">
                <span aria-hidden="true" className={cn('text-center', g.passed ? 'text-ok' : 'text-ink-muted')}>
                  {g.passed ? '✓' : '–'}
                </span>
                <span className="font-medium">
                  {GATE_LABEL[g.name] ?? g.name.replaceAll('_', ' ')}
                  <span className="ml-1 text-[0.75rem] font-normal text-ink-muted">{g.passed ? 'passed' : 'failed'}</span>
                </span>
                <span className="text-[0.82rem] text-ink-muted">{g.message}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <OrchestratorLog events={events} diseaseId={diseaseId} version={version} />
      {error !== null && (
        <Notice tone="error" className="mt-4">
          The collection failed{error ? `: ${error}` : ''}. Try the search again, or choose another disease.
        </Notice>
      )}
    </div>
  )
}
