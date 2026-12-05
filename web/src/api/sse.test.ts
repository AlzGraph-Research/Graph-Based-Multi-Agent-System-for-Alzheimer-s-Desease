import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useEventStream } from './sse'

class FakeEventSource {
  static instances: FakeEventSource[] = []
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSED = 2
  readyState = FakeEventSource.OPEN
  onerror: ((e: Event) => void) | null = null
  private listeners = new Map<string, ((e: MessageEvent) => void)[]>()
  url: string

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  addEventListener(type: string, fn: (e: MessageEvent) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn])
  }

  close() {
    this.readyState = FakeEventSource.CLOSED
  }

  emit(type: string, id: number, data: object) {
    const ev = new MessageEvent(type, { data: JSON.stringify(data), lastEventId: String(id) })
    for (const fn of this.listeners.get(type) ?? []) fn(ev)
  }
}

describe('useEventStream', () => {
  beforeEach(() => {
    FakeEventSource.instances = []
    vi.stubGlobal('EventSource', FakeEventSource)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('deduplicates events by id', () => {
    const { result } = renderHook(() => useEventStream('/api/discoveries/x/events'))
    const es = FakeEventSource.instances[0]
    act(() => {
      es.emit('step', 1, { seq: 1, type: 'step', step: 'candidates', status: 'running' })
      es.emit('step', 1, { seq: 1, type: 'step', step: 'candidates', status: 'running' })
      es.emit('step', 2, { seq: 2, type: 'step', step: 'candidates', status: 'done' })
    })
    expect(result.current.events.length).toBe(2)
    expect(result.current.events.map((e) => e.id)).toEqual([1, 2])
    expect(result.current.done).toBe(false)
  })

  it('marks the stream done and closes it on the finished event', () => {
    const { result } = renderHook(() => useEventStream('/api/discoveries/x/events'))
    const es = FakeEventSource.instances[0]
    act(() => es.emit('finished', 3, { seq: 3, type: 'finished', status: 'done', error: null }))
    expect(result.current.done).toBe(true)
    expect(es.readyState).toBe(FakeEventSource.CLOSED)
  })

  it('opens nothing for a null url', () => {
    const { result } = renderHook(() => useEventStream(null))
    expect(FakeEventSource.instances).toHaveLength(0)
    expect(result.current.events).toEqual([])
  })
})
