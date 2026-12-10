import cytoscape from 'cytoscape'
import { useEffect, useRef } from 'react'
import type { ClusterResource, RunStatus } from '@/api/types'
import type { FlowMessage, FlowNode } from '@/lib/agentFlow'
import { resId } from '@/lib/agentFlow'
import { RESOURCE_COLOURS, STATUS_COLOURS } from '@/lib/colours'

const TONE = { ok: '#5b8a3c', bad: '#b4442f', info: '#1e4e8c' }

const STYLE: cytoscape.StylesheetJson = [
  {
    selector: 'node',
    style: {
      'background-color': 'data(colour)', label: 'data(label)', width: 26, height: 26,
      'font-family': 'Inter, system-ui, sans-serif', 'font-size': 12, color: '#1d1d1d',
      'text-valign': 'bottom', 'text-margin-y': 4, 'border-width': 1, 'border-color': '#8b8478',
    },
  },
  { selector: 'node[kind = "orchestrator"]', style: { shape: 'diamond', width: 40, height: 40, 'font-weight': 600 } },
  { selector: 'node[kind = "cluster"]', style: { shape: 'diamond', width: 36, height: 36, 'font-weight': 600 } },
  { selector: 'node[kind = "stage"]', style: { shape: 'round-rectangle', width: 30, height: 22 } },
  { selector: 'node[kind = "writer"]', style: { shape: 'hexagon' } },
  { selector: 'node[kind = "resource"]', style: { shape: 'round-rectangle', width: 34, height: 22 } },
  { selector: 'node.speaking', style: { 'border-width': 3, 'border-color': '#1d1d1d', 'font-weight': 600 } },
  {
    selector: 'edge',
    style: { width: 1.2, 'line-color': '#d9d3c7', 'curve-style': 'straight', 'target-arrow-shape': 'none' },
  },
  { selector: 'edge.cluster', style: { 'line-style': 'dashed' } },
  {
    selector: 'edge.msg',
    style: { width: 3.5, 'line-color': 'data(colour)', 'target-arrow-color': 'data(colour)',
             'target-arrow-shape': 'triangle', 'curve-style': 'bezier', 'z-index': 10 },
  },
]

/** The agents as a fixed-layout network; `active` is drawn as an arrow from sender to
 *  receiver. The cytoscape instance is rebuilt only when `nodes` or `edges` change (keep
 *  them memoized). */
export function AgentNetwork({ nodes, edges, statuses, resources, active, height = 560, label }: {
  nodes: FlowNode[]
  edges: [string, string][]
  statuses: Record<string, RunStatus>
  resources: ClusterResource[]
  active: FlowMessage | null
  height?: number
  label: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const cyRef = useRef<cytoscape.Core | null>(null)
  useEffect(() => {
    const container = box.current
    if (!container) return
    const cy = cytoscape({
      container,
      elements: [
        ...nodes.map((n) => ({ group: 'nodes' as const,
                               data: { id: n.id, label: n.label, kind: n.kind, colour: STATUS_COLOURS.idle },
                               position: { x: n.x, y: n.y } })),
        ...edges.map(([a, b]) => ({ group: 'edges' as const, data: { id: `${a}->${b}`, source: a, target: b },
                                    classes: a === 'cluster' || b === 'cluster' ? 'cluster' : '' })),
      ],
      style: STYLE,
      layout: { name: 'preset', fit: true, padding: 30 },
      boxSelectionEnabled: false,
      userZoomingEnabled: false,
      autoungrabify: true,
    })
    cyRef.current = cy
    return () => { cyRef.current = null; cy.destroy() }
  }, [nodes, edges])

  useEffect(() => {
    const cy = cyRef.current
    if (!cy) return
    const busy = new Map(resources.map((r) => [resId(r.id), r]))
    cy.batch(() => {
      cy.nodes().forEach((n) => {
        const r = busy.get(n.id())
        const colour = r
          ? RESOURCE_COLOURS[r.running.length ? 'busy' : r.kind === 'cloud' || r.available ? 'available' : 'away']
          : n.id() === 'cluster' ? STATUS_COLOURS.running
          : STATUS_COLOURS[statuses[n.id()] ?? (n.data('kind') === 'orchestrator' ? 'running' : 'idle')]
        n.data('colour', colour)
        n.toggleClass('speaking', !!active && (n.id() === active.from || n.id() === active.to))
      })
      cy.remove(cy.edges('.msg'))
      if (active && active.from !== active.to && cy.getElementById(active.from).nonempty()
          && cy.getElementById(active.to).nonempty()) {
        cy.add({ group: 'edges', classes: 'msg',
                 data: { id: 'msg', source: active.from, target: active.to, colour: TONE[active.tone] } })
      }
    })
  }, [statuses, resources, active, nodes, edges])

  return (
    <div ref={box} data-testid="agent-network" role="img" aria-label={label}
         className="w-full border border-rule bg-white" style={{ height }} />
  )
}
