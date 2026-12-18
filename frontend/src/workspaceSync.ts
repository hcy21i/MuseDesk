import { useCallback, useEffect, useRef, useState } from 'react'
import { request } from './bridge'
import type { Account, Snapshot } from './types'

type AccountState = Pick<Account, 'running' | 'embedded' | 'floating' | 'combined' | 'unread' | 'suspended'>
type Delta = {
  syncRevision: number
  changes: Partial<Snapshot>
  updatedAccounts?: Account[]
  states?: Record<string, AccountState>
}

export function applyDelta(base: Snapshot, delta: Delta): Snapshot {
  if (delta.syncRevision <= base.syncRevision) return base
  const next = { ...base, ...delta.changes, syncRevision: delta.syncRevision }
  if (delta.updatedAccounts || delta.states) {
    const updated = new Map(delta.updatedAccounts?.map(a => [a.id, a]))
    next.accounts = next.accounts.map(a => {
      const state = delta.states?.[a.id]
      return updated.get(a.id) ?? (state ? { ...a, ...state } : a)
    })
  }
  return next
}

export function useWorkspaceSync(busy: string, onError: (message: string) => void) {
  const [data, setData] = useState<Snapshot | null>(null)
  const current = useRef<Snapshot | null>(null)
  const pending = useRef(false)
  const queued = useRef(false)
  const uiSavingRef = useRef(0)
  const commitSnapshot = useCallback((next: Snapshot) => {
    if (current.current && next.syncRevision <= current.current.syncRevision) return
    current.current = next
    setData(next)
  }, [])

  const sync = useCallback(async () => {
    if (!window.pywebview || document.hidden) return
    if (pending.current) {
      queued.current = true
      return
    }
    pending.current = true
    try {
      do {
        queued.current = false
        const base = current.current
        if (!base) {
          commitSnapshot(await request<Snapshot>('snapshot'))
        } else {
          const delta = await request<Delta | { snapshot: Snapshot }>('runtimeState', { since: base.syncRevision })
          // A command may have committed a newer baseline during this round trip.
          if (current.current !== base) queued.current = true
          else if (uiSavingRef.current === 0) {
            if ('snapshot' in delta) {
              // The backend may have restarted with a lower revision.
              current.current = null
              commitSnapshot(delta.snapshot)
            } else {
              commitSnapshot(applyDelta(base, delta))
            }
          }
        }
      } while (queued.current && !document.hidden)
    } finally {
      pending.current = false
    }
  }, [commitSnapshot])

  useEffect(() => {
    if (busy) return
    let cancelled = false
    const refresh = () => void sync().catch(error => {
      if (!cancelled && !current.current) onError((error as Error).message)
    })
    window.addEventListener('pywebviewready', refresh)
    document.addEventListener('visibilitychange', refresh)
    refresh()
    const interval = window.setInterval(refresh, data?.activeEmbedded ? 30000 : 8000)
    return () => {
      cancelled = true
      window.clearInterval(interval)
      window.removeEventListener('pywebviewready', refresh)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [busy, !!data?.activeEmbedded, sync, onError])

  return { data, commitSnapshot, sync, uiSavingRef }
}
