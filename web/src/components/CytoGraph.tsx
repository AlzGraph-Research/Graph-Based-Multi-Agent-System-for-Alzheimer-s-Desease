import cytoscape from 'cytoscape'
import { useEffect, useRef } from 'react'
import type { Cytoscape, NodeKind } from '@/api/types'
import { NODE_COLOURS } from '@/lib/colours'

const FIT_MAX_ZOOM = 1.2

const STYLE: cytoscape.StylesheetJson = [
  {
    selector: 'node',
    style: {
      'background-color': (n: cytoscape.NodeSingular) =>
        NODE_COLOURS[n.data('kind') as NodeKind] ?? NODE_COLOURS.gene,
      label: 'data(label)',
      width: 16,
      height: 16,
      'font-family': 'Inter, system-ui, sans-serif',
      'font-size': 11,
      color: '#1d1d1d',
      'text-valign': 'bottom',
      'text-margin-y': 2,
      'text-wrap': 'ellipsis',
      'text-max-width': '90px',
      'text-background-color': '#ffffff',
      'text-background-opacity': 0.7,
      'text-background-padding': '1px',
    },
  },
  { selector: 'node[kind = "pathway"]', style: { shape: 'round-rectangle', width: 18, height: 13 } },
  { selector: 'node[kind = "disease"]', style: { shape: 'diamond', width: 18, height: 18 } },
  { selector: 'node.centre', style: { width: 24, height: 24, 'font-size': 13, 'font-weight': 600 } },
  {
    selector: 'node:selected',
    style: { 'border-width': 2, 'border-color': '#1d1d1d', 'font-weight': 600 },
  },
  {
    selector: 'edge',
    style: { width: 0.8, 'line-color': '#cfc9bc', 'curve-style': 'haystack' },
  },
  {
    selector: 'edge[kind = "membership"]',
    style: { 'line-color': '#5b8a3c', 'line-style': 'dashed', 'line-opacity': 0.55,
             'curve-style': 'straight' },
  },
]

const live = new Map<HTMLElement, cytoscape.Core>()

/** Replace every drawn graph by a PNG of it (the canvas does not reach the printed page) and
 *  return the function that puts the live graphs back. */
export function swapGraphsForImages(): () => void {
  const undo: (() => void)[] = []
  live.forEach((cy, box) => {
    const img = document.createElement('img')
    img.src = cy.png({ full: true, scale: 2, bg: '#ffffff' })
    img.alt = box.getAttribute('aria-label') ?? ''
    img.className = 'print-graph'
    box.after(img)
    box.style.display = 'none'
    undo.push(() => { img.remove(); box.style.display = '' })
  })
  return () => undo.forEach((f) => f())
}

/** While the page prints (the button or Ctrl+P), show the graphs as images. */
export function usePrintSwap() {
  useEffect(() => {
    let restore: (() => void) | null = null
    const before = () => { restore ??= swapGraphsForImages() }
    const after = () => { restore?.(); restore = null }
    window.addEventListener('beforeprint', before)
    window.addEventListener('afterprint', after)
    return () => { window.removeEventListener('beforeprint', before); window.removeEventListener('afterprint', after); after() }
  }, [])
}

/** Start every node on a circle in the order the API sent them, so `cose` (with
 *  `randomize: false`) lays out the same graph the same way every time. */
function elementsOf(g: Cytoscape, centre?: string): cytoscape.ElementDefinition[] {
  const r = 40 + g.nodes.length * 4
  const nodes = g.nodes.map((n, i) => {
    const a = (2 * Math.PI * i) / Math.max(1, g.nodes.length)
    return { group: 'nodes' as const, data: { ...n.data }, classes: n.data.id === centre ? 'centre' : '',
             position: { x: r * Math.cos(a), y: r * Math.sin(a) } }
  })
  const edges = g.edges.map((e) => ({ group: 'edges' as const, data: { ...e.data } }))
  return [...nodes, ...edges]
}

/** An interactive network drawn with cytoscape (`cose` force layout). The instance is
 *  rebuilt when `elements` changes and destroyed on unmount. */
export function CytoGraph({ elements, centre, onSelect, height = 480, zoom = true, label }: {
  elements: Cytoscape
  centre?: string // drawn larger: the node the view is built around
  onSelect?: (nodeId: string, kind: NodeKind) => void
  height?: number
  zoom?: boolean // mouse-wheel zoom; off for small figures inside a scrolling page
  label: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const select = useRef(onSelect)
  useEffect(() => { select.current = onSelect }, [onSelect])

  useEffect(() => {
    const container = box.current
    if (!container) return
    const cy = cytoscape({
      container,
      elements: elementsOf(elements, centre),
      style: STYLE,
      userZoomingEnabled: zoom,
      boxSelectionEnabled: false,
      minZoom: 0.2,
      maxZoom: 3,
    })
    // Fit the laid-out graph, but never zoom in so far that a small graph looks bloated.
    cy.one('layoutstop', () => {
      if (cy.zoom() > FIT_MAX_ZOOM) {
        cy.zoom(FIT_MAX_ZOOM)
        cy.center()
      }
    })
    cy.layout({
      name: 'cose', randomize: false, animate: false, fit: true, padding: 24,
      nodeDimensionsIncludeLabels: false, nodeRepulsion: () => 30000, nodeOverlap: 20,
      idealEdgeLength: () => 60, edgeElasticity: () => 100, gravity: 120, numIter: 2500,
    } as cytoscape.CoseLayoutOptions).run()
    cy.on('tap', 'node', (e) => select.current?.(e.target.id(), e.target.data('kind') as NodeKind))
    cy.on('mouseover', 'node', () => { container.style.cursor = 'pointer' })
    cy.on('mouseout', 'node', () => { container.style.cursor = '' })
    live.set(container, cy)
    return () => { live.delete(container); cy.destroy() }
  }, [elements, centre, zoom])

  return (
    <div ref={box} data-testid="cyto-graph" role="img" aria-label={label}
         className="w-full border border-rule bg-white" style={{ height }} />
  )
}
