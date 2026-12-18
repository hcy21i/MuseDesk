import { useEffect, useRef } from 'react'

// Keep the visible-page grace period independent of account updates and re-renders.
export function useAutoQuota(enabled: boolean, candidateCount: number, run: () => Promise<number>) {
  const running = useRef(false)
  useEffect(() => {
    if (!enabled || !candidateCount) return
    return startQuotaTimer(run, running)
  }, [enabled, candidateCount, run])
}

export function startQuotaTimer(run: () => Promise<number>, running: { current: boolean }) {
  let disposed = false
  let timer: number | undefined
  function schedule(seconds = 30) {
    window.clearTimeout(timer)
    if (!disposed && !document.hidden) timer = window.setTimeout(tick, seconds * 1000)
  }
  async function tick() {
    if (disposed || document.hidden) return
    if (running.current) return schedule()
    running.current = true
    try {
      schedule(await run())
    } finally {
      running.current = false
    }
  }
  const visibility = () => schedule()
  document.addEventListener('visibilitychange', visibility)
  schedule()
  return () => {
    disposed = true
    window.clearTimeout(timer)
    document.removeEventListener('visibilitychange', visibility)
  }
}
