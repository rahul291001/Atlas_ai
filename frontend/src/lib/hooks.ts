import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { api } from './api'

// --- tiny global invalidation bus: mutations bump keys, queries refetch ---------
const listeners = new Set<() => void>()
let version = 0
export function invalidate() {
  version++
  listeners.forEach((l) => l())
}
function useVersion() {
  return useSyncExternalStore(
    (cb) => { listeners.add(cb); return () => listeners.delete(cb) },
    () => version,
  )
}

export interface Query<T> {
  data: T | undefined
  error: string | null
  loading: boolean
  reload: () => void
}

/** GET a path; refetch on global invalidation and optionally on an interval. */
export function useApi<T>(path: string | null, opts: { poll?: number } = {}): Query<T> {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(!!path)
  const v = useVersion()
  const [tick, setTick] = useState(0)
  const mounted = useRef(true)

  useEffect(() => () => { mounted.current = false }, [])

  useEffect(() => {
    if (!path) return
    let cancelled = false
    setLoading((prev) => prev || data === undefined)
    api.get<T>(path)
      .then((d) => { if (!cancelled) { setData(d); setError(null) } })
      .catch((e: Error) => { if (!cancelled) setError(e.message) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, v, tick])

  useEffect(() => {
    if (!opts.poll || !path) return
    const id = setInterval(() => setTick((t) => t + 1), opts.poll)
    return () => clearInterval(id)
  }, [opts.poll, path])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { data, error, loading, reload }
}

/** Run a mutation, track busy/error, invalidate queries on success. */
export function useAction<A extends unknown[], R>(fn: (...args: A) => Promise<R>) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const run = useCallback(async (...args: A): Promise<R | undefined> => {
    setBusy(true)
    setError(null)
    try {
      const r = await fn(...args)
      invalidate()
      return r
    } catch (e) {
      setError((e as Error).message)
      return undefined
    } finally {
      setBusy(false)
    }
  }, [fn])
  return { run, busy, error, setError }
}
