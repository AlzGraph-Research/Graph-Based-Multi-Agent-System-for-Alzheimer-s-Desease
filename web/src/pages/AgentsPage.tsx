import { useEffect, useMemo, useState } from 'react'
import type { ClusterState, CollectEvent } from '@/api/types'
import { useApi } from '@/api/useApi'
import { AgentNetwork } from '@/components/AgentNetwork'
import { Notice } from '@/components/Notice'
import { PageHeader } from '@/components/PageHeader'
import {
  AGENT_LABELS, BASE_EDGES, BASE_NODES, clusterEdges, clusterKey, clusterMessages, clusterNodes,
  type FlowMessage, runMessages, statusesAt,
} from '@/lib/agentFlow'
import { RESOURCE_COLOURS, STATUS_COLOURS } from '@/lib/colours'
import { cn } from '@/lib/utils'
import { useRun } from '@/state/run'

const CLUSTER_POLL_MS = 5000
const PLAY_MS = 900
const NO_EVENTS: CollectEvent[] = []

const NAMES: Record<string, string> = {
  ...AGENT_LABELS, orchestrator: 'Orchestrator', graph: 'Knowledge graph', ranking: 'Ranking',
  evaluation: 'Evaluation', evidence: 'Evidence', gates: 'Data gates', snapshot: 'Version store',
  hypothesis: 'Hypothesis', critic: 'Critic', cluster: 'Compute orchestrator',
}
const nameOf = (id: string) => NAMES[id] ?? id.replace(/^res:/, '')

function useCluster(): ClusterState | null {
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setTick((n) => n + 1), CLUSTER_POLL_MS)
    return () => clearInterval(t)
  }, [])
  return useApi<ClusterState>('/cluster', { keep: true, reload: tick }).data
}

function windowText(s: number | null): string {
  if (s === null) return ''
  const h = Math.floor(s / 3600)
  const m = Math.round((s % 3600) / 60)
  return h ? `${h} h ${m} min of sleep window left` : `${m} min of sleep window left`
}

/** How the agents talk to each other: the selected version's collection replayed as
 *  messages on the agent network, plus the compute cluster live. */
export function AgentsPage() {
  const run = useRun()
  const base = run.diseaseId && run.version !== null && run.meta
    ? `/runs/${encodeURIComponent(run.diseaseId)}/v/${run.version}` : null
  // a new version starts its replay from scratch
  return <AgentsView key={base ?? ''} base={base} />
}

function AgentsView({ base }: { base: string | null }) {
  const run = useRun()
  const collecting = !!run.live && !run.live.done
  const stored = useApi<CollectEvent[]>(base && !collecting ? `${base}/trace` : null)
  const events = (collecting ? run.live?.events : stored.data) ?? NO_EVENTS
  const messages = useMemo(() => runMessages(events), [events])
  const cluster = useCluster()
  const cMessages = useMemo(() => clusterMessages(cluster).slice(-12).reverse(), [cluster])

  // replay position: the index of the shown message; null = follow the latest
  const [pos, setPos] = useState<number | null>(null)
  const [playing, setPlaying] = useState(false)
  const [focus, setFocus] = useState<FlowMessage | null>(null)
  const last = messages.length - 1
  const at = pos === null ? last : Math.min(pos, last)
  useEffect(() => {
    if (!playing) return
    const t = setInterval(() => setPos((p) => {
      const next = (p ?? -1) + 1
      if (next >= last) { setPlaying(false); return null }
      return next
    }), PLAY_MS)
    return () => clearInterval(t)
  }, [playing, last])

  const current = focus ?? (at >= 0 ? messages[at] : null)
  const statuses = useMemo(() => statusesAt(events, at >= 0 ? messages[at].seq : 0),
                           [events, messages, at])
  const key = clusterKey(cluster)
  const nodes = useMemo(() => [...BASE_NODES, ...clusterNodes(key)], [key])
  const edges = useMemo(() => [...BASE_EDGES, ...clusterEdges(key)], [key])

  return (
    <article>
      <PageHeader eyebrow="EXPLORE" title="Agent network" />
      <div className="prose-serif max-w-[44rem]">
        <p>
          Who talks to whom while a disease is studied. The Orchestrator sends the four data agents
          out, their data is merged into the knowledge graph, the graph methods rank candidates, the
          data gates report back, and the Orchestrator decides whether to fetch more. Each arrow is one
          message from this version’s run; play it back step by step. The Hypothesis and Critic agents
          talk when you run a discovery.
          {cluster?.enabled && ' On the right, the compute orchestrator places collections on the cloud worker or on team laptops whose owners are asleep.'}
        </p>
      </div>

      {!run.meta && <Notice className="mt-4">Choose a version to see its run.</Notice>}
      {stored.error && <Notice tone="error" className="mt-4">{stored.error}</Notice>}

      <div className="mt-5 flex flex-wrap items-center gap-2 text-[0.85rem]" aria-label="Replay">
        <button type="button" className="min-h-9 rounded-sm border border-rule px-3 hover:bg-accent"
                onClick={() => { setFocus(null); if (pos === null || at >= last) setPos(0); setPlaying((p) => !p) }}
                disabled={messages.length === 0}>
          {playing ? 'Pause' : 'Play'}
        </button>
        <button type="button" className="min-h-9 rounded-sm border border-rule px-3 hover:bg-accent"
                aria-label="Previous message" disabled={at <= 0}
                onClick={() => { setFocus(null); setPlaying(false); setPos(Math.max(0, at - 1)) }}>←</button>
        <button type="button" className="min-h-9 rounded-sm border border-rule px-3 hover:bg-accent"
                aria-label="Next message" disabled={at >= last}
                onClick={() => { setFocus(null); setPlaying(false); setPos(at + 1 >= last ? null : at + 1) }}>→</button>
        <input type="range" min={0} max={Math.max(0, last)} value={Math.max(0, at)}
               aria-label="Message" className="w-56" disabled={messages.length === 0}
               onChange={(e) => { setFocus(null); setPlaying(false); setPos(Number(e.target.value)) }} />
        <span className="text-ink-muted tabular-nums">
          {messages.length ? `${at + 1} / ${messages.length}` : 'no messages yet'}
          {collecting && ' · live'}
        </span>
      </div>

      <div className="mt-3">
        <AgentNetwork nodes={nodes} edges={edges} statuses={statuses}
                      resources={cluster?.resources ?? []} active={current}
                      label="Network of the agents; the highlighted arrow is the selected message" />
        {current && (
          <p className="mt-2 text-[0.88rem]" aria-live="polite" data-testid="current-message">
            <b>{nameOf(current.from)}</b>{current.from !== current.to && <> → <b>{nameOf(current.to)}</b></>}:{' '}
            <span className={cn(current.tone === 'bad' && 'text-destructive')}>{current.text}</span>
          </p>
        )}
        <Legend cluster={!!cluster?.enabled} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[3fr_2fr]">
        <section aria-labelledby="msg-h">
          <h2 id="msg-h" className="mb-2 font-serif text-[1.15rem] font-semibold">Messages in this run</h2>
          <ol className="max-h-[26rem] overflow-y-auto border-y border-rule text-[0.82rem]">
            {messages.map((m, i) => (
              <li key={`${m.seq}-${i}`}>
                <button type="button" onClick={() => { setFocus(null); setPlaying(false); setPos(i) }}
                        className={cn('grid w-full grid-cols-[2.5rem_11rem_1fr] gap-x-2 px-1 py-1 text-left hover:bg-accent',
                                      i === at && !focus && 'bg-panel font-medium')}>
                  <span className="text-ink-muted tabular-nums">{i + 1}</span>
                  <span>{nameOf(m.from)}{m.from !== m.to && ` → ${nameOf(m.to)}`}</span>
                  <span className={cn('truncate', m.tone === 'bad' && 'text-destructive')} title={m.text}>{m.text}</span>
                </button>
              </li>
            ))}
          </ol>
        </section>
        <section aria-labelledby="cluster-h">
          <h2 id="cluster-h" className="mb-2 font-serif text-[1.15rem] font-semibold">Compute cluster</h2>
          {!cluster?.enabled ? (
            <Notice>
              The compute cluster is off on this server: collections run on its own worker. With it on,
              the cloud orchestrator also lends team laptops while their owners sleep (docs/cluster.md).
            </Notice>
          ) : (
            <>
              <p className="mb-2 text-[0.82rem] text-ink-muted">Placement brain: {cluster.policy}</p>
              <ul className="border-y border-rule text-[0.82rem]">
                {cluster.resources.map((r) => (
                  <li key={r.id} className="flex gap-2 px-1 py-1">
                    <span aria-hidden="true" className="mt-1 inline-block size-2.5 rounded-full"
                          style={{ background: RESOURCE_COLOURS[r.running.length ? 'busy' : r.kind === 'cloud' || r.available ? 'available' : 'away'] }} />
                    <span className="font-medium">{r.id}</span>
                    <span className="text-ink-muted">
                      {r.kind === 'cloud' ? 'cloud' : 'laptop'} · speed {r.speed}
                      {r.running.length ? ` · running ${r.running.length}` : r.kind === 'physical'
                        ? ` · ${r.available ? windowText(r.window_left_s) || 'asleep' : r.reason}` : ''}
                    </span>
                  </li>
                ))}
              </ul>
              <h3 className="mt-3 mb-1 text-[0.8rem] font-medium">Recent cluster messages</h3>
              <ol className="text-[0.8rem]">
                {cMessages.length === 0 && <li className="text-ink-muted">none yet</li>}
                {cMessages.map((m) => (
                  <li key={m.seq}>
                    <button type="button" className="w-full px-1 py-0.5 text-left hover:bg-accent"
                            onClick={() => { setPlaying(false); setFocus(m) }}>
                      {nameOf(m.from)} → {nameOf(m.to)}:{' '}
                      <span className={cn(m.tone === 'bad' && 'text-destructive')}>{m.text}</span>
                    </button>
                  </li>
                ))}
              </ol>
            </>
          )}
        </section>
      </div>
    </article>
  )
}

function Legend({ cluster }: { cluster: boolean }) {
  const dot = (colour: string, text: string) => (
    <span className="inline-flex items-center gap-1">
      <span aria-hidden="true" className="inline-block size-2.5 rounded-full" style={{ background: colour }} />{text}
    </span>
  )
  return (
    <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[0.75rem] text-ink-muted">
      {dot(STATUS_COLOURS.running, 'working')}
      {dot(STATUS_COLOURS.done, 'done')}
      {dot(STATUS_COLOURS.failed, 'failed')}
      {dot(STATUS_COLOURS.idle, 'not yet')}
      <span>◆ orchestrator · ● data agent · ▭ pipeline step · ⬢ report writer</span>
      {cluster && <>{dot(RESOURCE_COLOURS.available, 'device free')}{dot(RESOURCE_COLOURS.busy, 'device busy')}{dot(RESOURCE_COLOURS.away, 'owner awake / away')}</>}
    </div>
  )
}
