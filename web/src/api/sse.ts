import { useEffect, useState } from 'react'

/** One server-sent event: `id` is the backend's seq, `type` the SSE event name. */
export interface Ev<T = unknown> {
  id: number
  type: string
  data: T
}

export interface EventStream<T> {
  events: Ev<T>[]
  done: boolean
  error: string | null
}

const EVENT_TYPES = ['step', 'finished'] as const
const EMPTY: EventStream<never> = { events: [], done: false, error: null }

/**
 * Subscribe to a server-sent event stream. Events are deduplicated by id, so the replay
 * that follows an automatic reconnect (Last-Event-ID) never doubles an entry. The stream
 * is closed after the "finished" event. Pass `null` to stay disconnected.
 */
export function useEventStream<T = unknown>(url: string | null): EventStream<T> {
  const [state, setState] = useState<EventStream<T> & { url: string | null }>(
    { ...EMPTY, url })

  // Reset when the url changes (state derived from props, no effect needed).
  if (state.url !== url) setState({ ...EMPTY, url })

  useEffect(() => {
    if (!url) return
    const es = new EventSource(url)

    const onEvent = (e: MessageEvent) => {
      const id = Number(e.lastEventId)
      let data: T
      try {
        data = JSON.parse(e.data) as T
      } catch {
        data = e.data as T
      }
      const finished = e.type === 'finished'
      if (finished) es.close()
      setState((s) => {
        if (s.events.some((ev) => ev.id === id)) return finished ? { ...s, done: true } : s
        return { ...s, events: [...s.events, { id, type: e.type, data }],
                 done: s.done || finished }
      })
    }

    for (const t of EVENT_TYPES) es.addEventListener(t, onEvent as EventListener)
    es.onerror = () => {
      // While CONNECTING the browser retries by itself; CLOSED means it gave up.
      if (es.readyState === EventSource.CLOSED) {
        setState((s) => (s.done ? s : { ...s, error: 'The live connection was lost.' }))
      }
    }
    return () => es.close()
  }, [url])

  return { events: state.events, done: state.done, error: state.error }
}
