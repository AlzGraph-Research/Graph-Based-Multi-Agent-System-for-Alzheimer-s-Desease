import { describe, expect, it } from 'vitest'
import type { ClusterState, CollectEvent } from '@/api/types'
import { BASE_EDGES, BASE_NODES, clusterEdges, clusterKey, clusterMessages, clusterNodes,
         runMessages, statusesAt } from './agentFlow'

const EVENTS: CollectEvent[] = [
  { seq: 1, type: 'note', message: 'Running on the sleeping device laptop-1 (attempt 1).' },
  { seq: 2, type: 'agent', agent: 'string', status: 'running', message: 'collecting', counts: {} },
  { seq: 3, type: 'agent', agent: 'string', status: 'done', message: '670 proteins', counts: {} },
  { seq: 4, type: 'stage', stage: 'graph', status: 'running', message: 'merging' },
  { seq: 5, type: 'stage', stage: 'graph', status: 'done', message: '900 nodes' },
  { seq: 6, type: 'gate', name: 'ppi_density', passed: false, metrics: {}, flagged: [], message: 'too sparse' },
  { seq: 7, type: 'decision', action: 'fetch_more', agent: 'string', params: { partners_per_seed: 20 },
    reason: 'add partners', accepted: true },
  { seq: 8, type: 'child', version: 3 },
  { seq: 9, type: 'finished', status: 'done', error: null },
]

describe('runMessages', () => {
  it('turns a run into messages between agents', () => {
    const m = runMessages(EVENTS)
    expect(m.map((x) => `${x.from}>${x.to}`)).toEqual([
      'cluster>orchestrator', 'orchestrator>string', 'string>graph', 'graph>ranking',
      'gates>orchestrator', 'orchestrator>string', 'orchestrator>snapshot', 'snapshot>orchestrator',
    ])
    expect(m[4]).toMatchObject({ tone: 'bad', text: 'ppi_density: failed. too sparse' })
    expect(m[5].text).toBe('fetch more (partners_per_seed=20): add partners')
  })

  it('only uses nodes that exist, and edges are drawn for every pipeline message', () => {
    const ids = new Set([...BASE_NODES.map((n) => n.id), 'cluster'])
    const pairs = new Set(BASE_EDGES.flatMap(([a, b]) => [`${a}>${b}`, `${b}>${a}`]))
    for (const m of runMessages(EVENTS)) {
      expect(ids.has(m.from) && ids.has(m.to)).toBe(true)
      if (m.from !== 'cluster') expect(pairs.has(`${m.from}>${m.to}`)).toBe(true)
    }
  })
})

describe('statusesAt', () => {
  it('replays the statuses up to a message', () => {
    expect(statusesAt(EVENTS, 2)).toEqual({ string: 'running' })
    expect(statusesAt(EVENTS, 6)).toEqual({ string: 'done', graph: 'done', gates: 'failed' })
    expect(statusesAt(EVENTS, 9).snapshot).toBe('done')
  })
})

describe('cluster view', () => {
  const state: ClusterState = {
    enabled: true, policy: 'rules',
    resources: [
      { id: 'cloud-space', kind: 'cloud', slots: 1, speed: 1, available: true, window_left_s: null,
        reason: '', running: [], free_slots: 1 },
      { id: 'laptop-1', kind: 'physical', slots: 1, speed: 2, available: false, window_left_s: null,
        reason: 'owner is back', running: [], free_slots: 1 },
    ],
    jobs: [],
    trace: [
      { seq: 1, ts: 0, from: 'laptop-1', to: 'cloud-orchestrator', type: 'heartbeat', job: null },
      { seq: 2, ts: 0, from: 'cloud-orchestrator', to: 'laptop-1', type: 'place', job: 'j1' },
      { seq: 3, ts: 0, from: 'laptop-1', to: 'cloud-orchestrator', type: 'preempted', job: 'j1' },
    ],
  }

  it('adds the compute orchestrator and one node per resource', () => {
    const key = clusterKey(state)
    expect(clusterNodes(key).map((n) => n.id)).toEqual(['cluster', 'res:cloud-space', 'res:laptop-1'])
    expect(clusterEdges(key)).toContainEqual(['cluster', 'res:laptop-1'])
    expect(clusterNodes(clusterKey({ ...state, enabled: false }))).toEqual([])
  })

  it('leaves heartbeats out of the messages', () => {
    const m = clusterMessages(state)
    expect(m.map((x) => x.text)).toEqual(['placed the job (j1)', 'stopped: owner is back (j1)'])
    expect(m[1]).toMatchObject({ from: 'res:laptop-1', to: 'cluster', tone: 'bad' })
  })
})
