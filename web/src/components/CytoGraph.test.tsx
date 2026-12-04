import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CytoGraph, usePrintSwap } from './CytoGraph'

vi.mock('cytoscape', () => {
  const cy = {
    one: vi.fn(), layout: () => ({ run: vi.fn() }), on: vi.fn(), destroy: vi.fn(),
    zoom: vi.fn(() => 1), center: vi.fn(), png: vi.fn(() => 'data:image/png;base64,AAAA'),
  }
  return { default: vi.fn(() => cy) }
})

afterEach(cleanup)

const graph = { nodes: [{ data: { id: 'A', label: 'A', kind: 'gene' as const } }], edges: [] }
const fire = (name: string) => window.dispatchEvent(new Event(name))
const imgs = () => document.querySelectorAll('img.print-graph').length

function Page() {
  usePrintSwap()
  return <CytoGraph elements={graph} label="fig" />
}

describe('print swap', () => {
  it('shows one image on beforeprint, ignores a second one, and restores afterprint', () => {
    render(<Page />)
    const box = screen.getByTestId('cyto-graph')
    fire('beforeprint')
    expect(imgs()).toBe(1)
    expect(box.style.display).toBe('none')
    fire('beforeprint')
    expect(imgs()).toBe(1)
    fire('afterprint')
    expect(imgs()).toBe(0)
    expect(box.style.display).toBe('')
  })

  it('restores the graph when the page unmounts while swapped', () => {
    const { unmount } = render(<Page />)
    const box = screen.getByTestId('cyto-graph')
    fire('beforeprint')
    unmount()
    expect(imgs()).toBe(0)
    expect(box.style.display).toBe('')
  })
})
