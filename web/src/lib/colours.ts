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
