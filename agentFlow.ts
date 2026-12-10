import type { AgentName, ClusterState, CollectEvent, RunStatus } from '@/api/types'
import { AGENTS } from '@/api/types'

/** The nodes of the agent network: the research agents, the pipeline stages they feed,
 *  and (when the cluster is on) the compute orchestrator and its resources. */
export type FlowNodeKind = 'orchestrator' | 'agent' | 'stage' | 'writer' | 'cluster' | 'resource'

export interface FlowNode {
  id: string
  label: string
  kind: FlowNodeKind
  x: number
  y: number
}

/** One message between two nodes, derived from a run event or a cluster trace entry. */
export interface FlowMessage {
  from: string
  to: string
  text: string
  tone: 'ok' | 'bad' | 'info'
  /** the event's sequence number (run events) or trace seq (cluster) */
  seq: number
  source: 'run' | 'cluster'
}

export const AGENT_LABELS: Record<AgentName, string> = {
  opentargets: 'Open Targets', string: 'STRING', pathways: 'Pathways', pubmed: 'PubMed',
}

/** Fixed positions: the same picture every time, read top to bottom like the pipeline. */
export const BASE_NODES: FlowNode[] = [
  { id: 'hypothesis', label: 'Hypothesis', kind: 'writer', x: -140, y: -170 },
  { id: 'critic', label: 'Critic', kind: 'writer', x: 140, y: -170 },
  { id: 'gates', label: 'Data gates', kind: 'stage', x: -300, y: 0 },
  { id: 'orchestrator', label: 'Orchestrator', kind: 'orchestrator', x: 0, y: 0 },
  { id: 'snapshot', label: 'Version store', kind: 'stage', x: 300, y: 0 },
  { id: 'opentargets', label: 'Open Targets', kind: 'agent', x: -330, y: 150 },
  { id: 'string', label: 'STRING', kind: 'agent', x: -110, y: 150 },
  { id: 'pathways', label: 'Pathways', kind: 'agent', x: 110, y: 150 },
  { id: 'pubmed', label: 'PubMed', kind: 'agent', x: 330, y: 150 },
  { id: 'graph', label: 'Knowledge graph', kind: 'stage', x: 0, y: 290 },
  { id: 'ranking', label: 'Ranking', kind: 'stage', x: -170, y: 410 },
  { id: 'evaluation', label: 'Evaluation', kind: 'stage', x: 170, y: 410 },
  { id: 'evidence', label: 'Evidence', kind: 'stage', x: 0, y: 520 },
]

/** Who talks to whom: the edges drawn even when no message is selected. */
export const BASE_EDGES: [string, string][] = [
  ...AGENTS.map((a) => ['orchestrator', a] as [string, string]),
  ...AGENTS.map((a) => [a, 'graph'] as [string, string]),
  ['graph', 'ranking'], ['ranking', 'evaluation'], ['evaluation', 'evidence'],
  ['evidence', 'pubmed'], ['evidence', 'gates'], ['gates', 'orchestrator'],
  ['orchestrator', 'snapshot'], ['orchestrator', 'hypothesis'], ['hypothesis', 'critic'],
  ['critic', 'orchestrator'],
]

const STAGE_NEXT: Record<string, [string, string]> = {
  graph: ['graph', 'ranking'],
  ranking: ['ranking', 'evaluation'],
  evaluation: ['evaluation', 'evidence'],
  evidence: ['evidence', 'gates'],
  snapshot: ['snapshot', 'orchestrator'],
}

const isAgent = (s: unknown): s is AgentName => AGENTS.includes(s as AgentName)

/** The messages a collection's events stand for, in order. */
export function runMessages(events: CollectEvent[]): FlowMessage[] {
  const out: FlowMessage[] = []
  const push = (from: string, to: string, text: string, tone: FlowMessage['tone'], seq: number) =>
    out.push({ from, to, text, tone, seq, source: 'run' })
  for (const e of events) {
    switch (e.type) {
      case 'agent':
        if (e.status === 'running') push('orchestrator', e.agent, `collect: ${e.message}`, 'info', e.seq)
        else if (e.status === 'done') push(e.agent, 'graph', e.message, 'ok', e.seq)
        else if (e.status === 'failed') push(e.agent, 'orchestrator', `failed: ${e.message}`, 'bad', e.seq)
        break
      case 'stage': {
        const [from, to] = STAGE_NEXT[e.stage] ?? [e.stage, 'orchestrator']
        if (e.status === 'done') push(from, to, e.message, 'ok', e.seq)
        else if (e.status === 'failed') push(e.stage, 'orchestrator', `failed: ${e.message}`, 'bad', e.seq)
        else if (e.stage === 'evidence') push('evidence', 'pubmed', e.message, 'info', e.seq)
        break
      }
      case 'gate':
        push('gates', 'orchestrator', `${e.name}: ${e.passed ? 'passed' : 'failed'}. ${e.message}`,
             e.passed ? 'ok' : 'bad', e.seq)
        break
      case 'decision':
        if (e.action === 'fetch_more' && isAgent(e.agent)) {
          const params = Object.entries(e.params ?? {}).map(([k, v]) => `${k}=${v}`).join(', ')
          push('orchestrator', e.agent, `fetch more${params ? ` (${params})` : ''}: ${e.reason}`,
               e.accepted ? 'info' : 'bad', e.seq)
        } else {
          push('orchestrator', 'snapshot', `${e.action ?? 'no decision'}: ${e.reason}`,
               e.accepted ? 'ok' : 'bad', e.seq)
        }
        break
      case 'child':
        push('orchestrator', 'snapshot', `started the automatic version v${e.version}`, 'info', e.seq)
        break
      case 'note':
        if (/^(Running on|Stopped on|The cluster)/.test(e.message)) {
          push('cluster', 'orchestrator', e.message, e.message.startsWith('Running') ? 'info' : 'bad', e.seq)
        } else {
          push('orchestrator', 'orchestrator', e.message, 'info', e.seq)
        }
        break
      case 'finished':
        push('snapshot', 'orchestrator', e.status === 'done' ? 'version finished' : `version ${e.status}${e.error ? `: ${e.error}` : ''}`,
             e.status === 'done' ? 'ok' : 'bad', e.seq)
        break
    }
  }
  return out
}

/** Each research agent's and stage's status once the events up to `seq` happened. */
export function statusesAt(events: CollectEvent[], seq: number): Record<string, RunStatus> {
  const out: Record<string, RunStatus> = {}
  for (const e of events) {
    if (e.seq > seq) break
    if (e.type === 'agent') out[e.agent] = e.status
    else if (e.type === 'stage') out[e.stage] = e.status
    else if (e.type === 'gate') out.gates = e.passed && out.gates !== 'failed' ? 'done' : 'failed'
    else if (e.type === 'finished') out.snapshot = e.status
  }
  return out
}

/** Node id of a cluster resource. */
export const resId = (id: string) => `res:${id}`

/** The cluster's resource ids ('' when the cluster is off): a stable key for the drawing. */
export const clusterKey = (state: ClusterState | null) =>
  state?.enabled ? ['cluster', ...state.resources.map((r) => r.id)].join('\n') : ''

const keyIds = (key: string) => (key ? key.split('\n').slice(1) : null)

/** The cluster's nodes: the compute orchestrator, then its resources in a column. */
export function clusterNodes(key: string): FlowNode[] {
  const ids = keyIds(key)
  if (!ids) return []
  const nodes: FlowNode[] = [{ id: 'cluster', label: 'Compute orchestrator', kind: 'cluster', x: 620, y: 150 }]
  ids.forEach((id, i) => {
    nodes.push({ id: resId(id), label: id, kind: 'resource', x: 840,
                 y: 150 + (i - (ids.length - 1) / 2) * 90 })
  })
  return nodes
}

export function clusterEdges(key: string): [string, string][] {
  const ids = keyIds(key)
  if (!ids) return []
  return [['orchestrator', 'cluster'], ...ids.map((id) => ['cluster', resId(id)] as [string, string])]
}

const CLUSTER_ID = (name: string | null) =>
  name === 'cloud-orchestrator' ? 'cluster' : name === 'app' ? 'orchestrator' : name ? resId(name) : 'cluster'

const TRACE_TEXT: Record<string, string> = {
  submit: 'new collection job', place: 'placed the job', assign: 'job delivered',
  started: 'job started', done: 'job finished', failed: 'job failed',
  preempted: 'stopped: owner is back', heartbeat: 'heartbeat', register: 'joined',
  result: 'result',
}

/** The cluster's recent messages (heartbeats left out: they are the background hum). */
export function clusterMessages(state: ClusterState | null): FlowMessage[] {
  if (!state?.enabled) return []
  return state.trace.filter((t) => t.type !== 'heartbeat').map((t) => ({
    from: CLUSTER_ID(t.from), to: CLUSTER_ID(t.to),
    text: `${TRACE_TEXT[t.type] ?? t.type}${t.job ? ` (${t.job})` : ''}`,
    tone: t.type === 'failed' || t.type === 'preempted' ? 'bad' : t.type === 'done' ? 'ok' : 'info',
    seq: t.seq, source: 'cluster' as const,
  }))
}
