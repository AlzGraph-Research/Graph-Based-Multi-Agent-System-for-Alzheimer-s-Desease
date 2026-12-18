import type { NodeKind } from '@/api/types'

/** Graph node colours by kind; `gene` is a gene that is neither a seed nor a ranked candidate. */
export const NODE_COLOURS: Record<NodeKind, string> = {
  seed: '#b4442f',
  novel: '#1e4e8c',
  pathway: '#5b8a3c',
  disease: '#6b4fa0',
  gene: '#9aa5b1',
}

/** Chart palette from the theme: one accent, muted greys for everything else. */
export const CHART = {
  accent: '#1e4e8c',
  muted: '#b9bec5',
  grid: '#e7e3da',
  axis: '#6b6760',
  font: 'Inter, system-ui, "Segoe UI", sans-serif',
}

/** Agent network (pages/AgentsPage): a step's status, and a compute resource's state. */
export const STATUS_COLOURS = {
  idle: '#c9cdd2', queued: '#c9cdd2', running: '#1e4e8c', done: '#5b8a3c', failed: '#b4442f',
} as const
export const RESOURCE_COLOURS = { busy: '#1e4e8c', available: '#5b8a3c', away: '#c9cdd2' } as const
