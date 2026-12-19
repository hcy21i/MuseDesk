import { useCallback, useEffect, useRef, useState } from 'react'
import { request, ExitChangeError } from './bridge'
import { useWorkspaceSync } from './workspaceSync'
import type { Mode, ThemePref, AccountView, Snapshot, Editor } from './types'

function pollProgress<T>(command: string, receive: (value: NonNullable<T>) => void) {
  let active = true
  let timer: number
  async function poll() {
    try {
      const result = await request<T>(command)
      if (active && result) receive(result)
    } catch {
      // The command itself reports failures. Progress is best-effort.
    } finally {
      if (active) timer = window.setTimeout(poll, 400)
    }
  }
  timer = window.setTimeout(poll, 400)
  return () => { active = false; window.clearTimeout(timer) }
}

export function useWorkspace(resetProxyFilters: () => void) {
  const [autoChecking, setAutoChecking] = useState(false)
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)
  const [quotaProgress, setQuotaProgress] = useState<{ done: number; total: number; current: string; cancelling?: boolean } | null>(null)
  const lastQuotaDoneRef = useRef(-1)
  const [accountProxySearch, setAccountProxySearch] = useState('')
  const [selectedProxy, setSelectedProxy] = useState('')
  const [editor, setEditor] = useState<Editor | null>(null)
  const [dialogError, setDialogError] = useState('')
  const [notice, setNotice] = useState<{ text: string; error?: boolean; confirmExit?: () => void; confirmLabel?: string; skillCopy?: string }>()
  const [busy, setBusy] = useState('')
  const [openingId, setOpeningId] = useState<string | null>(null)
  const [refreshingQuotaId, setRefreshingQuotaId] = useState<string | null>(null)
  const [copiedKey, setCopiedKey] = useState('')
  const copyTimerRef = useRef<number | undefined>(undefined)
  const [systemDark, setSystemDark] = useState(() => matchMedia('(prefers-color-scheme: dark)').matches)
  const [themePref, setThemePref] = useState<ThemePref>('system')
  const [railCollapsed, setRailCollapsed] = useState(true)
  const [accountView, setAccountView] = useState<AccountView>('grid')
  const reportError = useCallback((text: string) => setNotice({ text, error: true }), [])
  const { data, commitSnapshot, sync, uiSavingRef } = useWorkspaceSync(busy, reportError)
  const quotaRunning = autoChecking || busy === 'refreshAllQuotas'

  const dark = themePref === 'dark' ? true : themePref === 'light' ? false : systemDark

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
  }, [dark])

  useEffect(() => {
    const mq = matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => setSystemDark(mq.matches)
    mq.addEventListener('change', onChange)
    return () => {
      mq.removeEventListener('change', onChange)
      window.clearTimeout(copyTimerRef.current)
    }
  }, [])

  useEffect(() => {
    if (!data?.ui || uiSavingRef.current > 0) return
    setThemePref(data.ui.theme)
    setRailCollapsed(data.ui.railCollapsed)
    setAccountView(data.ui.accountView ?? 'grid')
  }, [data?.ui?.theme, data?.ui?.railCollapsed, data?.ui?.accountView])

  useEffect(() => {
    if ((notice?.error || notice?.text.includes('截图') || notice?.text.includes('已收藏') || notice?.text.includes('已复制文件')) && data?.activeEmbedded && railCollapsed) {
      void updateUi({ railCollapsed: false })
    }
    if (!notice || notice.error || notice.confirmExit || notice.skillCopy) return
    const timer = window.setTimeout(() => setNotice(current => current === notice ? undefined : current), 3500)
    return () => window.clearTimeout(timer)
  }, [notice])

  function edit(value: Editor) {
    setDialogError('')
    if (value.type === 'account') {
      setAccountProxySearch('')
      setSelectedProxy(value.account?.proxyId ?? '')
    }
    setEditor(value)
  }

  async function updateUi(patch: {
    theme?: ThemePref; railCollapsed?: boolean; accountView?: AccountView; allowSharedExit?: boolean
    guided?: boolean; compact?: boolean; performanceMode?: Mode; singleAccountMode?: boolean; autoQuota?: boolean; autoUpdate?: boolean
  }) {
    if (patch.theme !== undefined) setThemePref(patch.theme)
    if (patch.railCollapsed !== undefined) setRailCollapsed(patch.railCollapsed)
    if (patch.accountView !== undefined) setAccountView(patch.accountView)
    uiSavingRef.current += 1
    try {
      const snapshot = await request<Snapshot>('saveUi', patch)
      commitSnapshot(snapshot)
    } catch (error) {
      setNotice({ text: (error as Error).message, error: true })
    } finally {
      uiSavingRef.current -= 1
    }
  }

  function copyText(key: string, text: string) {
    const done = () => {
      setCopiedKey(key)
      window.clearTimeout(copyTimerRef.current)
      copyTimerRef.current = window.setTimeout(() => setCopiedKey(''), 1500)
    }
    const fallback = () => {
      const area = document.createElement('textarea')
      area.value = text
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      try {
        if (document.execCommand('copy')) done()
      } finally {
        area.remove()
      }
    }
    if (navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(text).then(done, fallback)
      return
    }
    fallback()
  }

  useEffect(() => {
    if (busy !== 'checkAllProxies') return
    setProgress(null)
    return pollProgress<typeof progress>('checkProgress', setProgress)
  }, [busy])

  useEffect(() => {
    setQuotaProgress(null)
    lastQuotaDoneRef.current = -1
    if (!quotaRunning) return
    return pollProgress<typeof quotaProgress>('quotaProgress', result => {
      setQuotaProgress(result)
      if (result.done > lastQuotaDoneRef.current) {
        lastQuotaDoneRef.current = result.done
        if (result.done > 0) void sync().catch(() => {})
      }
    })
  }, [quotaRunning, sync])

  const scheduleQuota = useCallback(async () => {
    setAutoChecking(true)
    try {
      const result = await request<{ retryAfter: number; notice?: string }>('scheduleQuota')
      if (result.notice) {
        await sync()
        setNotice(previous => previous ?? { text: result.notice! })
      }
      return result.retryAfter
    } catch (error) {
      reportError((error as Error).message)
      return 60
    } finally {
      setAutoChecking(false)
    }
  }, [sync, reportError])

  async function act(command: string, payload: object, success: string, inDialog = false) {
    setBusy(command)
    const targetId = (command === 'openEmbedded' || command === 'openAccount' || command === 'useSkillInMuse') && 'id' in payload
      && typeof (payload as { id?: unknown }).id === 'string'
      ? (payload as { id: string }).id
      : null
    if (targetId) setOpeningId(targetId)
    if (command === 'refreshQuota' && 'id' in payload && typeof (payload as { id?: unknown }).id === 'string') {
      setRefreshingQuotaId((payload as { id: string }).id)
    }
    setNotice(undefined)
    setDialogError('')
    try {
      const result = await request<(Snapshot & { skillCopy?: string }) | string | null>(command, payload)
      if (result === null) return
      if (typeof result === 'object') {
        commitSnapshot(result)
        if (command === 'importClash' || command === 'syncClash') {
          resetProxyFilters()
        }
      }
      const message = typeof result === 'string' ? result : result.notice || success
      if (message) {
        const skillCopy = typeof result === 'object' ? result.skillCopy : undefined
        setNotice({ text: message, error: !!skillCopy, skillCopy })
      }
      if (inDialog) setEditor(null)
    } catch (error) {
      const text = (error as Error).message
      if (error instanceof ExitChangeError && command === 'handoff') {
        setDialogError(text + ' 请先在工作台确认账号线路，再接续任务。')
      } else if (inDialog) setDialogError(text)
      else if (error instanceof ExitChangeError) {
        setNotice({ text, error: true, confirmLabel: command === 'refreshQuota' ? '确认新出口并重试' : '确认新出口并打开', confirmExit: () => {
          void act(command, { ...payload, acceptedExitIp: error.ip }, success)
        } })
      }
      else setNotice({ text, error: true })
    } finally {
      setBusy('')
      setOpeningId(null)
      setRefreshingQuotaId(null)
    }
  }

  async function cancelQuotaRefresh() {
    setQuotaProgress(prev => prev ? { ...prev, cancelling: true } : prev)
    try {
      await request<string>('cancelQuotaRefresh')
    } catch {
      // Serial inspection loop clears progress when interrupted.
    }
  }

  async function prepareContext() {
    setBusy('prepareContext')
    setNotice(undefined)
    try {
      const draft = await request<{ text: string; snapshot: Snapshot }>('prepareContext')
      commitSnapshot(draft.snapshot)
      edit({ type: 'context', text: draft.text })
    } catch (error) {
      setNotice({ text: (error as Error).message, error: true })
    } finally {
      setBusy('')
    }
  }

  const run = (command: string, payload: object) => void act(command, payload, '')
  return {
    data, busy, setBusy, notice, setNotice, openingId, refreshingQuotaId, progress, quotaProgress,
    copiedKey, copyText, themePref, railCollapsed, setRailCollapsed, dark, accountView, updateUi,
    commitSnapshot, act, run, cancelQuotaRefresh, quotaRunning, scheduleQuota, sync, prepareContext, editor, setEditor, edit,
    dialogError, setDialogError, selectedProxy, setSelectedProxy, accountProxySearch, setAccountProxySearch,
  }
}

export type WorkspaceState = ReturnType<typeof useWorkspace>
