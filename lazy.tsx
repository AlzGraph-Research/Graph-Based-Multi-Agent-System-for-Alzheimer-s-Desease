import { lazy, Suspense } from 'react'
import { Notice } from '@/components/Notice'

// Code-split: the charts (Recharts) and the network view (cytoscape) load with their pages,
// while the shell stays on screen.
const Ask = lazy(() => import('./Ask').then((m) => ({ default: m.Ask })))
const AgentsPage = lazy(() => import('./AgentsPage').then((m) => ({ default: m.AgentsPage })))
const AgentPage = lazy(() => import('./AgentPage').then((m) => ({ default: m.AgentPage })))
const GraphPage = lazy(() => import('./GraphPage').then((m) => ({ default: m.GraphPage })))
const Report = lazy(() => import('./Report').then((m) => ({ default: m.Report })))

const fallback = <Notice>Loading…</Notice>

export function LazyAgentPage() {
  return <Suspense fallback={fallback}><AgentPage /></Suspense>
}

export function LazyGraphPage() {
  return <Suspense fallback={fallback}><GraphPage /></Suspense>
}

export function LazyReport() {
  return <Suspense fallback={fallback}><Report /></Suspense>
}

export function LazyAsk() {
  return <Suspense fallback={fallback}><Ask /></Suspense>
}

export function LazyAgentsPage() {
  return <Suspense fallback={fallback}><AgentsPage /></Suspense>
}
