import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowLeft, ArrowRight, ArrowUpDown, ArrowUpRight, Bell, Check,
  CircleHelp, Clock, Copy, Download, FileText, FolderOpen, FolderPlus, Github, Globe2, Layers3, LayoutGrid, List,
  LoaderCircle, Monitor, Moon, Network, Ellipsis, Pencil, Pin, Plus, Power, RotateCw, Search,
  Settings2, ShieldAlert, Sparkles, Square, Sun, Trash2, Upload, X,
} from 'lucide-react'
import { SkillCommunity, type CommunityRepo } from './skill-community'
import './styles.css'

type Kind = 'chrome' | 'edge'
type ThemePref = 'system' | 'light' | 'dark'
type AccountView = 'grid' | 'list'
type AccountFilter = 'all' | 'active' | 'stopped' | 'attention'
type AccountSort = 'default' | 'active' | 'quota'
type SkillSummary = {
  id: string; name: string; description: string; tags: string[]; kind: 'file' | 'bundle';
  entryFile: string; path: string; dirPath: string; fileCount: number; sizeBytes: number;
  updatedAt: string; preview: string; githubSource?: { repo: string; url: string; path: string }
}
type SkillDetail = SkillSummary & { body: string; raw: string; files: string[] }
type SkillSource = { name: string } & ({ skillId: string } | { url: string })
type Review = {
  sessionState: 'unknown' | 'signedIn' | 'needsLogin'
  quotaUsed: number | null
  quotaReset: string | null
  reviewAt: string | null
  updatedAt: string
  planName?: string
  extraTokens?: string
  extraUsed?: number | null
  extraRemaining?: string
  extraNeverExpires?: boolean
}
type ExtraQuotaInfo = {
  used: number | null
  remaining: string | null
  raw: string | null
  neverExpires: boolean
}
type Account = {
  id: string; name: string; note: string; browser: Kind; proxyId: string | null; running: boolean;
  review?: Review; embedded?: boolean; suspended?: boolean; language?: string; launchExitIp?: string
  group?: string; pinned?: boolean
}
type Proxy = {
  id: string; name: string; scheme: string; host?: string; port?: number; authenticated: boolean;
  assignedTo: string | null; assignedCount?: number; exitIp: string | null; checkedAt: string | null;
  museCheck?: { ok: boolean; at: string }; unavailable?: boolean; exitError?: string;
  source?: string; sourceLabel?: string; latencyMs?: number
}
type ClashSource = { path: string; label: string; filter: string; exclude: string; count: number }
type Browser = { kind: Kind; path: string; available: boolean; custom: string }
type Snapshot = {
  accounts: Account[]; proxies: Proxy[]; browsers: Browser[]; notice?: string;
  skills?: SkillSummary[];
  activeEmbedded: string | null; allowSharedExit?: boolean;
  ui?: { theme: ThemePref; railCollapsed: boolean; accountView?: AccountView; singleAccountMode?: boolean };
  clash: { source: string; core: string; filter: string; exclude: string; sources?: ClashSource[] }
}
type Reply<T> = { ok: true; data: T } | { ok: false; error: string; exitChange?: string }
type Tab = 'accounts' | 'skills' | 'proxies' | 'settings'
type Editor = { type: 'account'; account?: Account } | { type: 'proxy'; proxy?: Proxy } |
  { type: 'review'; account: Account } |
  { type: 'skill'; skill?: SkillDetail } |
  { type: 'removeSkill'; id: string; name: string } |
  { type: 'restore' } |
  { type: 'resetProfile'; account: Account } |
  { type: 'context'; text: string } |
  { type: 'clean'; mode: 'failed' | 'unbound' | 'duplicate'; count: number } |
  { type: 'removeSource'; source: string; label: string; count: number } |
  { type: 'remove'; entity: 'Account' | 'Proxy'; id: string; name: string }

declare global {
  interface Window {
    pywebview?: { api: { dispatch<T>(command: string, payload: object): Promise<Reply<T>> } }
  }
}

const MUSE_PATH =
  'M5.91 3.869C6.777 3.869 7.396 4.546 7.396 5.607 7.396 6.669 7.225 7.626 6.941 9.659 6.738 11.084 ' +
  '6.389 13.258 6.243 14.162 6.523 13.628 7.178 12.378 7.294 12.144 8.666 9.375 10.096 6.901 10.508 ' +
  '6.246 11.054 5.372 11.535 5.021 12.278 5.021 12.664 5.022 13.124 5.217 13.352 5.477 13.66 5.829 ' +
  '13.725 6.398 13.714 7.019 13.698 7.97 13.574 9.486 13.405 11.177 13.33 11.929 13.185 13.466 13.087 ' +
  '14.496 13.965 12.925 15.591 10.035 16.246 9.025 16.817 8.146 17.392 7.579 18.164 7.579 18.83 7.579 ' +
  '19.651 8.05 19.603 9.302 19.531 11.149 19.264 15.174 19.143 16.979 19.96 15.79 21.033 14.029 21.436 ' +
  '13.367 21.842 12.698 22.26 12.157 22.894 12.139 23.544 12.12 23.979 12.562 23.999 13.244 24.019 ' +
  '13.927 23.612 14.694 23.072 15.565 22.486 16.511 21.831 17.523 21.033 18.468 20.236 19.413 19.502 ' +
  '20.131 18.384 20.131 17.382 20.131 16.677 19.465 16.628 18.246 16.602 17.607 16.723 16.234 16.814 ' +
  '15.16 16.92 13.917 17.048 12.717 17.137 11.923 16.256 13.535 14.402 16.912 13.568 18.23 12.752 19.52 ' +
  '12.355 19.974 11.493 19.975 10.631 19.975 10.253 19.354 10.241 18.42 10.227 17.407 10.988 11.324 ' +
  '11.246 9.297 10.828 10.191 9.801 12.385 9.157 13.69 8.534 14.953 7.489 17.135 6.73 18.393 6.184 ' +
  '19.298 5.57 19.975 4.66 19.975 3.75 19.975 3.236 19.363 3.236 18.379 3.236 17.395 3.521 15.756 ' +
  '3.827 13.723 3.98 12.739 4.155 11.667 4.352 10.53 4.496 9.708 4.746 8.26 4.9 7.371 4.2 8.461 2.941 ' +
  '10.423 2.558 11.014 2.131 11.671 1.749 12.15 1.115 12.15 0.416 12.15 0 11.605 0 10.971 0 10.337 ' +
  '0.322 9.848 0.846 8.988 1.518 7.883 2.726 6.377 3.388 5.586 4.168 4.654 4.947 3.869 5.91 3.869Z'

function MuseIcon({ size = 20, variant = 'color' }: { size?: number; variant?: 'color' | 'mono' }) {
  const gid = useId()
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      {variant === 'color' && (
        <defs>
          <linearGradient id={gid} x1="31.979" y1="26.171" x2="5.981" y2="-3.014" gradientUnits="userSpaceOnUse">
            <stop offset=".255" stopColor="#0082FB" />
            <stop offset=".697" stopColor="#0064E0" />
            <stop offset="1" stopColor="#0040DC" />
          </linearGradient>
        </defs>
      )}
      <path d={MUSE_PATH} fill={variant === 'color' ? `url(#${gid})` : 'currentColor'} />
    </svg>
  )
}

function MuseDeskMark({ size = 36 }: { size?: number }) {
  const uid = useId()
  const bgId = `${uid}-bg`
  const cardId = `${uid}-card`
  const museId = `${uid}-muse`
  return (
    <svg width={size} height={size} viewBox="0 0 128 128" fill="none" aria-hidden="true" className="brand-svg">
      <defs>
        <linearGradient id={bgId} x1="8" y1="6" x2="120" y2="122" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#0F1B4C" />
          <stop offset=".52" stopColor="#1B4BE4" />
          <stop offset="1" stopColor="#0088FF" />
        </linearGradient>
        <linearGradient id={cardId} x1="64" y1="35" x2="64" y2="112" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#FFFFFF" />
          <stop offset="1" stopColor="#EDF3FF" />
        </linearGradient>
        <linearGradient id={museId} x1="31.979" y1="26.171" x2="5.981" y2="-3.014" gradientUnits="userSpaceOnUse">
          <stop offset=".255" stopColor="#0082FB" />
          <stop offset=".697" stopColor="#0064E0" />
          <stop offset="1" stopColor="#0040DC" />
        </linearGradient>
      </defs>
      <rect x="6" y="6" width="116" height="116" rx="28" fill={`url(#${bgId})`} />
      <rect x="7" y="7" width="114" height="114" rx="27" stroke="#FFFFFF" strokeOpacity=".22" strokeWidth="2" />
      <rect x="24" y="18" width="80" height="26" rx="10" fill="#FFFFFF" fillOpacity=".22" />
      <rect x="18" y="26" width="92" height="30" rx="13" fill="#FFFFFF" fillOpacity=".34" />
      <rect x="14" y="38" width="100" height="76" rx="18" fill="#081236" fillOpacity=".22" />
      <rect x="14" y="35" width="100" height="77" rx="18" fill={`url(#${cardId})`} />
      <g transform="translate(32.2 42.7) scale(2.65)">
        <path d={MUSE_PATH} fill={`url(#${museId})`} />
      </g>
      <circle cx="98" cy="48" r="8.5" fill="#FFFFFF" />
      <circle cx="98" cy="48" r="5.5" fill="#10B981" />
    </svg>
  )
}

const names = { chrome: 'Chrome', edge: 'Microsoft Edge' }
const languages: Record<string, string> = {
  '': '跟随系统',
  'en-US': '英语（美国）en-US',
  'en-GB': '英语（英国）en-GB',
  'ja-JP': '日语 ja-JP',
  'zh-CN': '简体中文 zh-CN',
  'zh-TW': '繁体中文 zh-TW',
  'de-DE': '德语 de-DE',
}
const tabs = [
  { id: 'accounts', label: '账号工作台', icon: Layers3 },
  { id: 'skills', label: 'Skill 社区', icon: Sparkles },
  { id: 'proxies', label: 'IP 与代理池', icon: Network },
  { id: 'settings', label: '浏览器设置', icon: Settings2 },
] as const

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })

function formatDate(value: string | null | undefined) {
  return value ? dateFormat.format(new Date(value)) : '—'
}

function localInput(value: string | null | undefined) {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}

function reviewDue(review: Review | undefined, now: number) {
  return !!review?.reviewAt && Date.parse(review.reviewAt) - now <= 6 * 60 * 60 * 1000
}

function getExtraQuota(review?: Review): ExtraQuotaInfo | null {
  if (!review) return null
  const hasExtra = review.extraUsed != null || !!review.extraRemaining || !!review.extraTokens
  if (!hasExtra) return null
  let used = review.extraUsed ?? null
  if (used == null && review.extraTokens) {
    const pctMatch = review.extraTokens.match(/(?:已用|已使用)\s*(\d+(?:\.\d+)?)\s*%|(\d+(?:\.\d+)?)\s*%\s*used/i)
    const rawPct = pctMatch?.[1] ?? pctMatch?.[2]
    if (rawPct != null) {
      const parsed = Number(rawPct)
      if (Number.isFinite(parsed) && parsed >= 0 && parsed <= 100) used = parsed
    }
  }
  let remainingDetail = review.extraRemaining?.trim() || null
  if (!remainingDetail && review.extraTokens) {
    const parenMatch = review.extraTokens.match(/[（(]\s*([^）)]+)\s*[）)]/)
    if (parenMatch?.[1]) remainingDetail = parenMatch[1].trim()
  }
  return {
    used,
    remaining: remainingDetail,
    raw: review.extraTokens ?? null,
    neverExpires: Boolean(review.extraNeverExpires),
  }
}

function remaining(value: string, now: number) {
  const minutes = Math.ceil((Date.parse(value) - now) / 60_000)
  if (minutes <= 0) return '已到提醒时间'
  if (minutes < 60) return `还有 ${minutes} 分钟`
  if (minutes < 24 * 60) return `还有 ${Math.ceil(minutes / 60)} 小时`
  return `还有 ${Math.ceil(minutes / (24 * 60))} 天`
}

async function request<T>(command: string, payload: object = {}): Promise<T> {
  if (!window.pywebview) throw new Error('请从 Windows 桌面入口启动。')
  const reply = await window.pywebview.api.dispatch<T>(command, payload)
  if (!reply.ok) {
    if (reply.exitChange) throw new ExitChangeError(reply.error, reply.exitChange)
    throw new Error(reply.error)
  }
  return reply.data
}

function loadCommunityRepos(keyword: string) {
  return request<CommunityRepo[]>('findCommunityRepos', { keyword })
}

class ExitChangeError extends Error {
  constructor(message: string, readonly ip: string) {
    super(message)
  }
}

function App() {
  const [data, setData] = useState<Snapshot | null>(null)
  const [tab, setTab] = useState<Tab>('accounts')
  const [search, setSearch] = useState('')
  const [accountFilter, setAccountFilter] = useState<AccountFilter>('all')
  const [accountSort, setAccountSort] = useState<AccountSort>('default')
  const [accountGroup, setAccountGroup] = useState('')
  const [skillSection, setSkillSection] = useState<'community' | 'local'>('community')
  const [skillSearch, setSkillSearch] = useState('')
  const [skillTag, setSkillTag] = useState('all')
  const [quickOpen, setQuickOpen] = useState(false)
  const [quickSearch, setQuickSearch] = useState('')
  const quickInput = useRef<HTMLInputElement>(null)
  const contextTextRef = useRef<HTMLTextAreaElement>(null)
  const collapsedBeforeQuickRef = useRef(false)
  const [proxySearch, setProxySearch] = useState('')
  const [sourceFilter, setSourceFilter] = useState('all')
  const [clashFilter, setClashFilter] = useState('')
  const [clashExclude, setClashExclude] = useState('')
  const [clashExpanded, setClashExpanded] = useState(false)
  const [proxyFilter, setProxyFilter] = useState('all')
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)
  const [quotaProgress, setQuotaProgress] = useState<{ done: number; total: number; current: string; cancelling?: boolean } | null>(null)
  const lastQuotaDoneRef = useRef(-1)
  const [network, setNetwork] = useState<{ tun: boolean; interface: string }>()
  const browserForm = useRef<HTMLFormElement>(null)
  const [profile, setProfile] = useState('')
  const [profiles, setProfiles] = useState<{ name: string; path: string }[]>([])
  const [accountProxySearch, setAccountProxySearch] = useState('')
  const [selectedProxy, setSelectedProxy] = useState('')
  const [editor, setEditor] = useState<Editor | null>(null)
  const [dialogError, setDialogError] = useState('')
  const [notice, setNotice] = useState<{ text: string; error?: boolean; confirmExit?: () => void; skillCopy?: string }>()
  const [skillTarget, setSkillTarget] = useState<SkillSource | null>(null)
  const [busy, setBusy] = useState('')
  const [openingId, setOpeningId] = useState<string | null>(null)
  const [refreshingQuotaId, setRefreshingQuotaId] = useState<string | null>(null)
  const [copiedKey, setCopiedKey] = useState('')
  const copyTimerRef = useRef<number | undefined>(undefined)
  const [systemDark, setSystemDark] = useState(() => matchMedia('(prefers-color-scheme: dark)').matches)
  const [themePref, setThemePref] = useState<ThemePref>('system')
  const [railCollapsed, setRailCollapsed] = useState(true)
  const [accountView, setAccountView] = useState<AccountView>('grid')
  const uiSavingRef = useRef(0)
  const lastSnapshotRef = useRef('')

  function commitSnapshot(next: Snapshot) {
    const serialized = JSON.stringify(next)
    if (serialized === lastSnapshotRef.current) return
    lastSnapshotRef.current = serialized
    setData(next)
  }

  const dark = themePref === 'dark' ? true : themePref === 'light' ? false : systemDark

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
  }, [dark])

  useEffect(() => {
    if (!quickOpen) return
    const frame = requestAnimationFrame(() => quickInput.current?.focus())
    return () => cancelAnimationFrame(frame)
  }, [quickOpen, railCollapsed])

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
    if (notice?.error && data?.activeEmbedded && railCollapsed) {
      void updateUi({ railCollapsed: false })
    }
  }, [notice])

  useEffect(() => {
    if (busy) return
    let cancelled = false
    let inFlight = false
    const refresh = async (showError = false) => {
      if (!window.pywebview || document.hidden || inFlight) return
      inFlight = true
      try {
        const snapshot = await request<Snapshot>('snapshot')
        if (!cancelled && uiSavingRef.current === 0) commitSnapshot(snapshot)
      } catch (error) {
        if (showError && !cancelled) setNotice({ text: String((error as Error).message), error: true })
      } finally {
        inFlight = false
      }
    }
    const onReady = () => void refresh(true)
    window.addEventListener('pywebviewready', onReady)
    document.addEventListener('visibilitychange', onReady)
    void refresh(true)
    const interval = window.setInterval(refresh, data?.activeEmbedded ? 30000 : 8000)
    return () => {
      cancelled = true
      window.clearInterval(interval)
      window.removeEventListener('pywebviewready', onReady)
      document.removeEventListener('visibilitychange', onReady)
    }
  }, [busy, !!data?.activeEmbedded])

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
    singleAccountMode?: boolean
  }) {
    if (patch.theme !== undefined) setThemePref(patch.theme)
    if (patch.railCollapsed !== undefined) setRailCollapsed(patch.railCollapsed)
    if (patch.accountView !== undefined) setAccountView(patch.accountView)
    uiSavingRef.current += 1
    try {
      const snapshot = await request<Snapshot>('saveUi', patch)
      lastSnapshotRef.current = JSON.stringify(snapshot)
      setData(snapshot)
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

  useEffect(() => { setClashFilter(data?.clash.filter ?? '') }, [data?.clash.filter])
  useEffect(() => { setClashExclude(data?.clash.exclude ?? '') }, [data?.clash.exclude])

  useEffect(() => {
    if (busy !== 'checkAllProxies') return
    let active = true
    setProgress(null)
    const timer = window.setInterval(() => {
      void request<typeof progress>('checkProgress').then(
        result => { if (active && result) setProgress(result) }, () => {},
      )
    }, 400)
    return () => { active = false; window.clearInterval(timer) }
  }, [busy])

  useEffect(() => {
    if (busy !== 'refreshAllQuotas') {
      setQuotaProgress(null)
      lastQuotaDoneRef.current = -1
      return
    }
    let active = true
    lastQuotaDoneRef.current = -1
    setQuotaProgress(null)
    const timer = window.setInterval(() => {
      void request<typeof quotaProgress>('quotaProgress').then(
        result => {
          if (!active || !result) return
          setQuotaProgress(result)
          if (result.done > lastQuotaDoneRef.current) {
            lastQuotaDoneRef.current = result.done
            if (result.done > 0) {
              void request<Snapshot>('snapshot').then(
                snap => { if (active && uiSavingRef.current === 0) commitSnapshot(snap) },
                () => {},
              )
            }
          }
        },
        () => {},
      )
    }, 400)
    return () => { active = false; window.clearInterval(timer) }
  }, [busy])

  useEffect(() => {
    if (tab !== 'settings' || !data) return
    let active = true
    const refresh = () => {
      void request<NonNullable<typeof network>>('outboundNetwork').then(
        result => { if (active) setNetwork(result) }, () => {},
      )
    }
    refresh()
    const timer = window.setInterval(refresh, 15000)
    return () => { active = false; window.clearInterval(timer) }
  }, [tab, !!data])

  useEffect(() => {
    if (tab !== 'proxies' || !data) return
    let active = true
    request<{ name: string; path: string }[]>('listClashProfiles').then(
      items => { if (active) setProfiles(items) }, () => { if (active) setProfiles([]) },
    )
    return () => { active = false }
  }, [tab, !!data])

  const sources = data?.clash.sources ?? []
  const proxies = data?.proxies ?? []
  const skills = data?.skills ?? []
  const allSkillTags = [...new Set(skills.flatMap(skill => skill.tags))].sort()

  useEffect(() => {
    if (skillTag !== 'all' && !skills.some(skill => skill.tags.includes(skillTag))) {
      setSkillTag('all')
    }
  }, [skillTag, skills])

  useEffect(() => {
    if (sourceFilter === 'all') return
    if (sourceFilter === 'manual') {
      if (!proxies.some(proxy => proxy.scheme !== 'clash')) setSourceFilter('all')
      return
    }
    if (!sources.some(item => item.path.toLowerCase() === sourceFilter.toLowerCase())) {
      setSourceFilter('all')
    }
  }, [sourceFilter, sources, proxies])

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
        lastSnapshotRef.current = JSON.stringify(result)
        setData(result)
        if (command === 'importClash' || command === 'syncClash') setClashExpanded(false)
      }
      const message = typeof result === 'string' ? result : result.notice || success
      if (message) {
        const skillCopy = typeof result === 'object' ? result.skillCopy : undefined
        setNotice({ text: message, error: !!skillCopy, skillCopy })
      }
      if (inDialog) setEditor(null)
    } catch (error) {
      const text = (error as Error).message
      if (inDialog) setDialogError(text)
      else if (error instanceof ExitChangeError) {
        setNotice({ text, error: true, confirmExit: () => {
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
      setData(draft.snapshot)
      edit({ type: 'context', text: draft.text })
    } catch (error) {
      setNotice({ text: (error as Error).message, error: true })
    } finally {
      setBusy('')
    }
  }

  const accounts = [...(data?.accounts ?? [])].sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned))
  const now = Date.now()
  const exitCounts = new Map<string, number>()
  const exitGroups = new Map<string, Proxy[]>()
  for (const proxy of proxies) {
    if (proxy.exitIp && !proxy.unavailable) {
      exitCounts.set(proxy.exitIp, (exitCounts.get(proxy.exitIp) ?? 0) + 1)
      if (!proxy.exitError) {
        const list = exitGroups.get(proxy.exitIp) ?? []
        list.push(proxy)
        exitGroups.set(proxy.exitIp, list)
      }
    }
  }
  const accountEffectiveIp = new Map<string, string>()
  const accountIpCounts = new Map<string, number>()
  for (const account of accounts) {
    const proxy = proxies.find(item => item.id === account.proxyId)
    const historical = proxy && !proxy.exitError && !proxy.unavailable ? proxy.exitIp : null
    const effective = account.launchExitIp || historical || null
    if (effective) {
      accountEffectiveIp.set(account.id, effective)
      accountIpCounts.set(effective, (accountIpCounts.get(effective) ?? 0) + 1)
    }
  }
  const accountMeta = new Map<string, {
    proxy: Proxy | undefined
    effectiveIp: string | null
    ipConflict: boolean
    drifted: boolean
    isActive: boolean
    needsAttention: boolean
    statePill: { label: string; tone: 'online' | 'warn' | 'muted' }
  }>()
  const allowSharedExit = !!data?.allowSharedExit
  for (const account of accounts) {
    const proxy = proxies.find(item => item.id === account.proxyId)
    const effectiveIp = accountEffectiveIp.get(account.id) ?? null
    const ipConflict = !!effectiveIp && (accountIpCounts.get(effectiveIp) ?? 0) > 1
    const drifted = !!(account.launchExitIp && proxy?.exitIp && !proxy.exitError && !proxy.unavailable
      && account.launchExitIp !== proxy.exitIp)
    const isActive = !!(account.embedded || account.running)
    const needsAttention = account.review?.sessionState === 'needsLogin' || reviewDue(account.review, now)
      || !!proxy?.unavailable || (!allowSharedExit && ipConflict)
    const statePill = account.embedded
      ? (account.suspended ? { label: '内嵌休眠', tone: 'warn' as const } : { label: '内嵌运行', tone: 'online' as const })
      : account.running
        ? { label: '外部运行', tone: 'online' as const }
        : { label: '已关闭', tone: 'muted' as const }
    accountMeta.set(account.id, { proxy, effectiveIp, ipConflict, drifted, isActive, needsAttention, statePill })
  }

  let duplicateCleanCount = 0
  for (const group of exitGroups.values()) {
    if (group.length < 2) continue
    const unboundCount = group.filter(item => !item.assignedTo).length
    duplicateCleanCount += unboundCount === group.length ? group.length - 1 : unboundCount
  }
  const healthy = (proxy: Proxy) => !!proxy.exitIp && !proxy.exitError && !proxy.unavailable
  const canChooseProxy = (proxy: Proxy, account?: Account) => {
    if (proxy.id === account?.proxyId) return true
    if (proxy.unavailable) return false
    if (allowSharedExit) return true
    const ip = !proxy.exitError ? proxy.exitIp : null
    const ownExit = account && accountEffectiveIp.get(account.id)
    return !proxy.assignedTo && (!ip || (accountIpCounts.get(ip) ?? 0) <= Number(ip === ownExit))
  }
  const failed = (proxy: Proxy) => !!proxy.exitError || !!proxy.unavailable
  const failedProxyCount = proxies.filter(failed).length
  const manualProxyCount = proxies.filter(proxy => proxy.scheme !== 'clash').length
  const sourceScopedProxies = proxies.filter(proxy => {
    if (sourceFilter === 'all') return true
    if (sourceFilter === 'manual') return proxy.scheme !== 'clash'
    return proxy.scheme === 'clash' && (proxy.source || data?.clash.source || '').toLowerCase() === sourceFilter.toLowerCase()
  })
  const proxyFilterCounts = {
    all: sourceScopedProxies.length,
    healthy: sourceScopedProxies.filter(healthy).length,
    duplicate: sourceScopedProxies.filter(proxy => !!proxy.exitIp && (exitCounts.get(proxy.exitIp) ?? 0) > 1).length,
    unbound: sourceScopedProxies.filter(proxy => !proxy.assignedTo).length,
    failed: sourceScopedProxies.filter(failed).length,
  }
  const shownProxies = sourceScopedProxies.filter(proxy => {
    if (![proxy.name, proxy.exitIp, proxy.assignedTo, proxy.sourceLabel].join(' ').toLowerCase().includes(proxySearch.trim().toLowerCase())) return false
    if (proxyFilter === 'healthy') return healthy(proxy)
    if (proxyFilter === 'failed') return failed(proxy)
    if (proxyFilter === 'unbound') return !proxy.assignedTo
    if (proxyFilter === 'duplicate') return !!proxy.exitIp && (exitCounts.get(proxy.exitIp) ?? 0) > 1
    return true
  }).sort((a, b) => Number(healthy(b)) - Number(healthy(a)) || Number(failed(a)) - Number(failed(b))
    || (a.latencyMs ?? Number.MAX_SAFE_INTEGER) - (b.latencyMs ?? Number.MAX_SAFE_INTEGER))
  const importFilters = { filter: clashFilter, exclude: clashExclude }

  async function browseBrowser(kind: Kind) {
    setBusy('browseBrowser')
    setNotice(undefined)
    try {
      const path = await request<string | null>('browseBrowser', { kind })
      const input = browserForm.current?.elements.namedItem(kind)
      if (path && input instanceof HTMLInputElement) input.value = path
    } catch (error) {
      setNotice({ text: (error as Error).message, error: true })
    } finally {
      setBusy('')
    }
  }
  const attention = accounts.filter(account => account.review?.sessionState === 'needsLogin' || reviewDue(account.review, now))
  const activeCount = accounts.filter(account => account.running || account.embedded).length
  const accountFilterCounts: Record<AccountFilter, number> = {
    all: accounts.length,
    active: accounts.filter(account => accountMeta.get(account.id)?.isActive).length,
    stopped: accounts.filter(account => !accountMeta.get(account.id)?.isActive).length,
    attention: accounts.filter(account => accountMeta.get(account.id)?.needsAttention).length,
  }
  const searchTerm = search.trim().toLowerCase()
  const groups = [...new Set(accounts.flatMap(account => account.group ? [account.group] : []))].sort()
  const shownAccounts = accounts.filter(account => {
    const meta = accountMeta.get(account.id)!
    const hay = [account.name, account.note, account.group, names[account.browser], meta.proxy?.name, meta.effectiveIp].join(' ').toLowerCase()
    if (accountGroup && account.group !== accountGroup) return false
    if (!hay.includes(searchTerm)) return false
    if (accountFilter === 'active') return meta.isActive
    if (accountFilter === 'stopped') return !meta.isActive
    if (accountFilter === 'attention') return meta.needsAttention
    return true
  })
  if (accountSort === 'active') {
    const rank = (account: Account) => account.embedded && !account.suspended ? 0 : account.running || account.embedded ? 1 : 2
    shownAccounts.sort((a, b) => rank(a) - rank(b))
  } else if (accountSort === 'quota') {
    shownAccounts.sort((a, b) => (a.review?.quotaUsed ?? 999) - (b.review?.quotaUsed ?? 999))
  }
  if (accountSort !== 'default') {
    shownAccounts.sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned))
  }

  const title = tabs.find(item => item.id === tab)?.label
  const descriptions = {
    accounts: '管理各账号的独立浏览器配置，直接在工作台同步周额度与额外额度并打开 Muse。',
    skills: skillSection === 'community' ? '浏览公开 Skill，按用途查找并查看 GitHub 原文。' : '管理已保存的 Skill，切换账号时可以复制内容或定位文件。',
    proxies: '为账号绑定固定的代理配置，按需查看该代理的实际出口 IP。',
    settings: '管理本机浏览器和工作区备份。',
  }

  const shownSkills = skills.filter(skill => {
    if (skillTag !== 'all' && !skill.tags.includes(skillTag)) return false
    const needle = skillSearch.trim().toLowerCase()
    if (!needle) return true
    return [skill.name, skill.description, skill.tags.join(' '), skill.entryFile, skill.id, skill.preview,
      skill.githubSource?.repo ?? '', skill.githubSource?.path ?? '']
      .join(' ').toLowerCase().includes(needle)
  })

  async function openSkillEditor(id: string) {
    setBusy('readSkill')
    setNotice(undefined)
    try {
      const detail = await request<SkillDetail>('readSkill', { id })
      edit({ type: 'skill', skill: detail })
    } catch (error) {
      setNotice({ text: (error as Error).message, error: true })
    } finally {
      setBusy('')
    }
  }

  async function copySkillBody(id: string, name: string) {
    try {
      const detail = await request<SkillDetail>('readSkill', { id })
      copyText('skill-body-' + id, detail.raw)
      setNotice({ text: `已复制 Skill「${name}」全文，可直接粘贴到 Muse 对话框。` })
    } catch (error) {
      setNotice({ text: (error as Error).message, error: true })
    }
  }

  function openWithSkill(source: SkillSource, id: string) {
    setSkillTarget(null)
    void act('useSkillInMuse', { ...source, id }, '')
  }

  function useSkill(source: SkillSource) {
    if (accounts.length === 1) openWithSkill(source, accounts[0].id)
    else if (accounts.length > 1) setSkillTarget(source)
    else {
      setTab('accounts')
      setNotice({ text: '先添加一个 Muse 账号，再在对话中使用 Skill。' })
    }
  }

  function submitEditor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editor) return
    const fields = Object.fromEntries(new FormData(event.currentTarget))
    if (editor.type === 'account') {
      void act('saveAccount', {
        ...fields, id: editor.account?.id, pinned: fields.pinned === 'on',
        autoProxy: selectedProxy === '__auto__',
      }, '账号已保存。', true)
    } else if (editor.type === 'proxy') {
      void act('saveProxy', { ...fields, id: editor.proxy?.id }, '代理已保存。', true)
    } else if (editor.type === 'review') {
      const iso = (field: string) => fields[field] ? new Date(String(fields[field])).toISOString() : null
      try {
        void act('saveAccountReview', {
          id: editor.account.id,
          sessionState: editor.account.review?.sessionState ?? 'unknown',
          quotaUsed: editor.account.review?.quotaUsed ?? null,
          quotaReset: editor.account.review?.quotaReset ?? null,
          reviewAt: iso('reviewAt'),
        }, '复查提醒已保存。', true)
      } catch {
        setDialogError('请填写有效的日期和时间。')
      }
    } else if (editor.type === 'skill') {
      void act('saveSkill', {
        id: editor.skill?.id || undefined,
        name: fields.name,
        description: fields.description,
        tags: fields.tags,
        body: fields.body,
      }, 'Skill 已保存。', true)
    } else if (editor.type === 'removeSkill') {
      void act('deleteSkill', { id: editor.id }, '已移除 Skill。', true)
    } else if (editor.type === 'restore') {
      void act('restoreBackup', {}, '工作区已恢复。', true)
    } else if (editor.type === 'resetProfile') {
      void act('resetAccountProfile', { id: editor.account.id }, '', true)
    } else if (editor.type === 'context') {
      void act('exportContext', { text: fields.text }, '', true)
    } else if (editor.type === 'clean') {
      void act('cleanProxies', { mode: editor.mode }, '', true)
    } else if (editor.type === 'removeSource') {
      void act('removeClashSource', { source: editor.source }, '', true)
    } else if (editor.type === 'remove') {
      void act(
        'delete' + editor.entity,
        editor.entity === 'Account' ? { id: editor.id, closeActive: true } : { id: editor.id },
        '已移除。',
        true,
      )
    }
  }

  const activeAccount = accounts.find(item => item.id === data?.activeEmbedded)
  const canSleepOthers = accounts.some(account => account.id !== activeAccount?.id && account.embedded && !account.suspended)
  const hasOtherEmbedded = accounts.some(account => account.id !== activeAccount?.id && account.embedded)

  function openQuickPicker() {
    setQuickSearch('')
    setQuickOpen(true)
    if (activeAccount && railCollapsed) {
      collapsedBeforeQuickRef.current = true
      void updateUi({ railCollapsed: false })
    }
  }

  function closeQuickPicker() {
    setQuickOpen(false)
    if (collapsedBeforeQuickRef.current) {
      collapsedBeforeQuickRef.current = false
      if (activeAccount && !railCollapsed) void updateUi({ railCollapsed: true })
    }
  }

  function switchAccount(account: Account) {
    setQuickOpen(false)
    const restoreCollapsed = collapsedBeforeQuickRef.current
    collapsedBeforeQuickRef.current = false
    if (restoreCollapsed) {
      setRailCollapsed(true)
      void updateUi({ railCollapsed: true }).finally(() => {
        void act('openEmbedded', { id: account.id }, '')
      })
      return
    }
    void act('openEmbedded', { id: account.id }, '')
  }

  useEffect(() => {
    function shortcut(event: Event) {
      if (!data || busy || editor) return
      const key = (event as CustomEvent<string>).detail
      if (key === 'k') openQuickPicker()
      else if (key === 'b' && activeAccount) {
        collapsedBeforeQuickRef.current = false
        setQuickOpen(false)
        void updateUi({ railCollapsed: !railCollapsed })
      } else if (/^[1-9]$/.test(key)) {
        const account = accounts[Number(key) - 1]
        if (account) switchAccount(account)
      }
    }
    function onKeyDown(event: KeyboardEvent) {
      if (!data || busy || editor || !event.ctrlKey || event.altKey || event.shiftKey || event.metaKey) return
      const key = event.key.toLowerCase()
      if (key === 'k') {
        event.preventDefault()
        openQuickPicker()
      } else if (key === 'b' && activeAccount) {
        event.preventDefault()
        collapsedBeforeQuickRef.current = false
        setQuickOpen(false)
        void updateUi({ railCollapsed: !railCollapsed })
      }
    }
    window.addEventListener('musedeskshortcut', shortcut)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('musedeskshortcut', shortcut)
      window.removeEventListener('keydown', onKeyDown)
    }
  })

  const quickMatches = quickOpen ? accounts.filter(account =>
    [account.name, account.group, account.note].join(' ').toLowerCase().includes(quickSearch.trim().toLowerCase())) : []
  const quickPicker = quickOpen && <>
    <label className="field">搜索账号<input ref={quickInput} value={quickSearch} onChange={event => setQuickSearch(event.target.value)}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return
        if (event.key === 'Enter' && quickMatches.length) switchAccount(quickMatches[0])
        if (event.key === 'Escape') closeQuickPicker()
      }} /></label>
    <nav className="quick-account-results" aria-label="搜索结果">
      {quickMatches.map(account => <button type="button" className="nav" key={account.id} onClick={() => switchAccount(account)}>
        <MuseIcon size={16} /><span className="rail-name">{account.name}</span>
        {account.group && <small className="rail-name">{account.group}</small>}
      </button>)}
      {!quickMatches.length && <p className="hint">没有匹配的账号。</p>}
    </nav>
  </>
  const openingAccount = busy === 'openEmbedded' || busy === 'openAccount' || busy === 'useSkillInMuse'
  const noticeView = !activeAccount && openingAccount ? <div className="notice" role="status"><LoaderCircle size={15} className="spin" /> 正在打开 Muse…</div>
    : notice && <div className={notice.error ? 'notice error' : 'notice'}
    role={notice.error ? 'alert' : 'status'}>
    <div>{notice.text}
      {notice.confirmExit && <button type="button" className="button" disabled={!!busy}
        onClick={notice.confirmExit}>确认新出口并打开</button>}
      {notice.skillCopy && <button type="button" className="button sm"
        onClick={() => copyText('muse-skill-copy', notice.skillCopy!)}>{copiedKey === 'muse-skill-copy' ? '已复制' : '复制 Skill'}</button>}
    </div>
    <button type="button" className="icon-button" aria-label="关闭提示" onClick={() => setNotice(undefined)}><X size={16} /></button>
  </div>

  if (activeAccount) {
    const proxy = proxies.find(item => item.id === activeAccount.proxyId)
    const activeIp = accountEffectiveIp.get(activeAccount.id)
    return <header className="embedded-topbar">
      <div className="embedded-tab-row">
        <button className="embedded-tool embedded-home" type="button" disabled={!!busy}
          onClick={() => void act('leaveEmbedded', {}, '')}><ArrowLeft size={15} />返回工作台</button>
        <span className="embedded-divider" aria-hidden="true" />
        <nav className="embedded-tabs" aria-label="切换账号">
          {accounts.map((account, index) => {
            const current = account.id === activeAccount.id
            const statusText = account.embedded ? (account.suspended ? ' · 已休眠' : ' · 运行中') : ''
            const shortcutText = index < 9 ? ` (Ctrl+${index + 1})` : ''
            return <button key={account.id} type="button" disabled={!!busy}
              className={current ? 'embedded-tab active' : openingId === account.id ? 'embedded-tab loading' : 'embedded-tab'}
              aria-current={current ? 'page' : undefined}
              aria-keyshortcuts={index < 9 ? `Control+${index + 1}` : undefined}
              title={`${account.name}${statusText}${shortcutText}`}
              onClick={() => switchAccount(account)}>
              {openingId === account.id ? <LoaderCircle className="spin" size={12} /> :
                <span className={account.embedded ? (account.suspended ? 'status-dot suspended' : 'status-dot online') : 'status-dot'} />}
              <span>{account.name}</span>
            </button>
          })}
        </nav>
        <div className="embedded-tab-actions">
          <span className="embedded-route" title={proxy?.name || '直连'}><Network size={13} /><span>{proxy?.name || '直连'}</span></span>
          <button className="embedded-tool" type="button" aria-label="快速切号" title="快速切号 (Ctrl+K)" disabled={!!busy}
            onClick={() => quickOpen ? closeQuickPicker() : openQuickPicker()}><Search size={15} /></button>
          <button className="embedded-tool" type="button" aria-label="刷新当前页" title="刷新当前页" disabled={!!busy}
            onClick={() => void act('navigateEmbedded', { action: 'reload' }, '')}><RotateCw size={15} /></button>
          <button className="embedded-tool" type="button" aria-label="更多工具" aria-expanded={!railCollapsed} title="更多工具 (Ctrl+B)"
            onClick={() => { collapsedBeforeQuickRef.current = false; setQuickOpen(false); void updateUi({ railCollapsed: !railCollapsed }) }}><Ellipsis size={19} /></button>
          <button className="embedded-tool embedded-close" type="button" aria-label="关闭当前页" title="关闭当前页" disabled={!!busy}
            onClick={() => void act('closeEmbedded', { id: activeAccount.id }, '')}><X size={15} /></button>
        </div>
      </div>
      {!railCollapsed && <div className="embedded-details">
        {noticeView}
        {quickOpen ? quickPicker : <div className="embedded-extra-tools">
          {([{ action: 'back', label: '后退', icon: ArrowLeft }, { action: 'forward', label: '前进', icon: ArrowRight }]).map(({ action, label, icon: Icon }) =>
            <button key={action} type="button" className="button sm" disabled={!!busy}
              onClick={() => void act('navigateEmbedded', { action }, '')}><Icon size={14} />{label}</button>)}
          <button type="button" className="button sm" disabled={!!busy || !canSleepOthers}
            onClick={() => void act('sleepOtherAccounts', {}, '')}><Moon size={14} />休眠其他账号</button>
          <button type="button" className="button sm" disabled={!!busy || !hasOtherEmbedded}
            onClick={() => void act('closeOtherEmbedded', {}, '')}><Power size={14} />释放其他后台</button>
          <button type="button" className="button sm" disabled={!!busy}
            onClick={() => void prepareContext()}><FileText size={14} />导出上下文</button>
          <button type="button" className="button sm" disabled={!!busy}
            onClick={() => void act('openAccount', { id: activeAccount.id }, '')}><Monitor size={14} />外部浏览器</button>
          <button type="button" className="button sm" onClick={() => void updateUi({ theme: dark ? 'light' : 'dark' })}>
            {dark ? <Sun size={14} /> : <Moon size={14} />}{dark ? '浅色主题' : '深色主题'}</button>
          {activeIp && <button type="button" className="button sm" onClick={() => copyText('rail-ip', activeIp)}>
            {copiedKey === 'rail-ip' ? <Check size={14} /> : <Copy size={14} />}{activeIp}</button>}
        </div>}
      </div>}
    </header>
  }

  return (
    <div className={dark ? 'shell dark' : 'shell'}>
      <aside className="sidebar">
        <div className="brand"><MuseDeskMark size={36} /><span>Muse Desk</span></div>
        <nav aria-label="工作区">
          {tabs.map(({ id, label, icon: Icon }) => {
            const badge = id === 'accounts' && attention.length > 0 ? { text: attention.length, tone: 'danger' }
              : id === 'accounts' && activeCount > 0 ? { text: activeCount, tone: 'online' }
              : id === 'skills' && skills.length > 0 ? { text: skills.length, tone: 'muted' }
              : id === 'proxies' && failedProxyCount > 0 ? { text: failedProxyCount, tone: 'warn' }
              : null
            return (
              <button key={id} className={id === tab ? 'nav active' : 'nav'} aria-current={id === tab ? 'page' : undefined}
                onClick={() => { setTab(id); setNotice(undefined) }}>
                <Icon size={17} />
                <span className="nav-label">{label}</span>
                {badge && <span className={`nav-badge ${badge.tone}`}>{badge.text}</span>}
              </button>
            )
          })}
        </nav>
        <div className="sidebar-bottom">
          <div className="local"><span className="local-dot" />Windows 本地工作区</div>
          <div className="theme-switch" role="group" aria-label="界面主题">
            {([
              ['light', '浅色', Sun, '浅色主题'],
              ['dark', '深色', Moon, '深色主题'],
              ['system', '自动', Monitor, '跟随 Windows 系统主题'],
            ] as const).map(([mode, label, Icon, tip]) => (
              <button key={mode} type="button"
                className={themePref === mode ? 'theme-opt active' : 'theme-opt'}
                aria-pressed={themePref === mode}
                aria-label={tip}
                title={tip}
                onClick={() => void updateUi({ theme: mode })}>
                <Icon size={13} />
                <span>{label}</span>
              </button>
            ))}
          </div>
          <button className="nav" disabled={!data || !!busy} onClick={() => void act('hideToTray', {}, '')}>
            <Monitor size={17} />收起到托盘
          </button>
        </div>
      </aside>

      <main className="workspace">
        <header className="heading">
          <div><h1>{title}</h1><p>{descriptions[tab]}</p></div>
          {tab === 'accounts' && <div className="heading-actions">
            {accounts.length > 0 && (busy === 'refreshAllQuotas'
              ? <>
                  <span className="pill accent quota-live-pill">
                    <LoaderCircle size={13} className="spin" />
                    {quotaProgress
                      ? `正在检查 ${quotaProgress.done}/${quotaProgress.total} · ${quotaProgress.current}`
                      : '准备检查额度…'}
                  </span>
                  <button type="button" className="button" disabled={!!quotaProgress?.cancelling}
                    onClick={() => void cancelQuotaRefresh()}>
                    <Square size={14} />{quotaProgress?.cancelling ? '正在停止…' : '停止'}
                  </button>
                </>
              : <button type="button" className="button" disabled={!data || !!busy}
                  onClick={() => void act('refreshAllQuotas', {}, '')}>
                  <RotateCw size={16} />更新全部额度
                </button>)}
            <button className="button primary" disabled={!data || !!busy}
              onClick={() => edit({ type: 'account' })}>
              <Plus size={18} />添加账号
            </button>
          </div>}
          {tab === 'skills' && skillSection === 'local' && <div className="heading-actions">
            <button type="button" className="button" disabled={!data || !!busy}
              onClick={() => void act('importSkillFiles', {}, '')}><Upload size={16} />导入文件</button>
            <button type="button" className="button" disabled={!data || !!busy}
              onClick={() => void act('importSkillFolder', {}, '')}><FolderPlus size={16} />导入文件夹</button>
            <button type="button" className="button primary" disabled={!data || !!busy}
              onClick={() => edit({ type: 'skill' })}><Plus size={18} />新建 Skill</button>
          </div>}
          {tab === 'proxies' && <button className="button primary" disabled={!data || !!busy}
            onClick={() => edit({ type: 'proxy' })}>
            <Plus size={18} />添加代理
          </button>}
        </header>

        {noticeView}

        {!data && <div className="surface loading" role="status">正在连接本地工作区…</div>}
        {data && tab === 'accounts' && (() => {
          const recordedValues = accounts.map(account => account.review?.quotaUsed).filter((value): value is number => value != null)
          const avgUsed = recordedValues.length > 0
            ? Math.round(recordedValues.reduce((sum, v) => sum + v, 0) / recordedValues.length)
            : null
          const avgRemaining = avgUsed != null ? Math.max(0, 100 - avgUsed) : null
          const extraEntries = accounts.map(a => getExtraQuota(a.review)).filter((item): item is ExtraQuotaInfo => item !== null)
          const extraUsedValues = extraEntries.map(item => item.used).filter((value): value is number => value != null)
          const avgExtraRemaining = extraUsedValues.length > 0
            ? Math.round(100 - extraUsedValues.reduce((sum, v) => sum + v, 0) / extraUsedValues.length)
            : null
          const signedInCount = accounts.filter(a => a.review?.sessionState === 'signedIn').length
          const needsLoginCount = accounts.filter(a => a.review?.sessionState === 'needsLogin').length
          const upcomingReset = accounts
            .filter(account => !!account.review?.quotaReset && Date.parse(account.review.quotaReset) > now)
            .sort((a, b) => Date.parse(a.review!.quotaReset!) - Date.parse(b.review!.quotaReset!))[0]
          return <>
          {attention.length > 0 && <div className="notice reminder">
            <span><Bell size={16} />{attention.length} 个账号需要查看登录状态或复查提醒</span>
            <button type="button" className="button" onClick={() => setAccountFilter('attention')}>查看需关注</button>
          </div>}
          {accounts.length > 0 && <div className="surface workbench-quota-strip" aria-label="额度汇总">
            <div className="workbench-quota-item">
              <span>周额度：</span>
              <strong>{avgRemaining != null ? `平均剩 ${avgRemaining}%` : '待更新'}</strong>
              <small>（已获取 {recordedValues.length}/{accounts.length}{upcomingReset ? ` · 最近重置 ${upcomingReset.name} ${remaining(upcomingReset.review!.quotaReset!, now)}` : ''}）</small>
            </div>
            <div className="workbench-quota-item">
              <span>额外额度：</span>
              <strong>{extraEntries.length > 0 ? `${extraEntries.length} 个账号可用` : '暂无'}</strong>
              {avgExtraRemaining != null && <small>（平均剩 {avgExtraRemaining}%）</small>}
            </div>
            <div className="workbench-quota-item">
              <small>{signedInCount} 已登录 · {needsLoginCount} 需登录</small>
              {attention.length > 0 && <button type="button" className="pill danger clickable"
                onClick={() => setAccountFilter('attention')}>{attention.length} 需关注</button>}
            </div>
          </div>}
          <div className="toolbar account-toolbar">
            <div className="summary"><strong>{accounts.length}</strong> 个账号 <span className="dot-separator" />
              <span className={activeCount > 0 ? 'status-dot online' : 'status-dot'} />{activeCount} 个窗口运行中</div>
            <div className="toolbar-controls">
              <button type="button" className="button" title="快速切号 (Ctrl+K)" disabled={!!busy || !accounts.length}
                onClick={openQuickPicker}><Search size={15} />快速切号</button>
              <label className="search"><Search size={16} /><input placeholder="搜索账号、节点或 IP" aria-label="搜索账号、节点或 IP"
                value={search} onChange={event => setSearch(event.target.value)} /></label>
              {(groups.length > 0 || accountGroup) && <label className="select-wrap">
                <select className="compact-select" aria-label="按分组筛选账号" value={accountGroup}
                  onChange={event => setAccountGroup(event.target.value)}>
                  <option value="">全部分组</option>
                  {groups.map(group => <option key={group} value={group}>{group}</option>)}
                </select>
              </label>}
              <label className="select-wrap" title="账号排序">
                <ArrowUpDown size={14} />
                <select className="compact-select" aria-label="账号排序" value={accountSort}
                  onChange={event => setAccountSort(event.target.value as AccountSort)}>
                  <option value="default">默认排序</option>
                  <option value="active">运行中优先</option>
                  <option value="quota">剩余额度优先</option>
                </select>
              </label>
              <div className="view-toggle" role="group" aria-label="账号显示方式">
                <button type="button" className={accountView === 'grid' ? 'view-btn active' : 'view-btn'}
                  aria-label="卡片视图" title="卡片视图" onClick={() => void updateUi({ accountView: 'grid' })}>
                  <LayoutGrid size={15} />
                </button>
                <button type="button" className={accountView === 'list' ? 'view-btn active' : 'view-btn'}
                  aria-label="列表视图" title="紧凑列表视图（适合大量账号）" onClick={() => void updateUi({ accountView: 'list' })}>
                  <List size={15} />
                </button>
              </div>
            </div>
          </div>
          {accounts.length > 0 && <div className="filter-pills account-filters" role="group" aria-label="按状态筛选账号">
            {([
              ['all', '全部'],
              ['active', '运行中'],
              ['stopped', '已关闭'],
              ['attention', '需关注'],
            ] as const).map(([key, label]) => (
              <button key={key} type="button"
                className={accountFilter === key ? 'filter-pill active' : 'filter-pill'}
                onClick={() => setAccountFilter(key)}>{label} <span>{accountFilterCounts[key]}</span></button>
            ))}
          </div>}
          {accounts.length === 0 ? <Empty icon={<MuseIcon size={28} />} title="添加第一个 Muse 账号"
            text="打开浏览器后在 Muse 官网登录。每个账号的浏览记录和登录状态独立保存。"
            action={<button className="button primary" onClick={() => edit({ type: 'account' })}><Plus size={17} />添加账号</button>} />
            : shownAccounts.length === 0 ? <Empty icon={<Search size={25} />} title="找不到匹配的账号"
              text="可清除搜索关键词或切换上方的筛选。"
              action={(search || accountGroup || accountFilter !== 'all') && <button className="button"
                onClick={() => { setSearch(''); setAccountGroup(''); setAccountFilter('all') }}>重置筛选</button>} />
            : accountView === 'list'
              ? <div className="surface account-list">
                <div className="account-list-header"><span>账号</span><span>状态与网络</span><span>周额度 / 额外额度</span><span>操作</span></div>
                {shownAccounts.map(account => {
                  const meta = accountMeta.get(account.id)!
                  const isOpening = openingId === account.id
                  const used = account.review?.quotaUsed
                  const extra = getExtraQuota(account.review)
                  return <article className="account-row" key={account.id}>
                    <div className="account-row-main">
                      <div className="avatar muse-avatar sm"><MuseIcon size={18} /></div>
                      <div className="identity">
                        <h2 title={account.name}>{account.name}</h2>
                        <span>
                          <Monitor size={12} />{names[account.browser]}
                          {account.pinned && <Pin size={12} aria-label="置顶" />}
                          {account.group && <span className="pill accent" title={account.group}>{account.group}</span>}
                          {account.language && <span className="pill muted">{account.language}</span>}
                          {account.note && <small className="account-row-note" title={account.note}>{account.note}</small>}
                        </span>
                      </div>
                    </div>
                    <div className="account-row-net">
                      <div className="proxy-badges">
                        <span className={`pill ${meta.statePill.tone}`}>
                          <span className={`status-dot ${meta.statePill.tone === 'online' ? 'online' : meta.statePill.tone === 'warn' ? 'suspended' : ''}`} />
                          {meta.statePill.label}
                        </span>
                        {account.review?.sessionState === 'needsLogin' && <span className="pill danger">需要登录</span>}
                        {meta.proxy?.unavailable && <span className="pill danger">节点不可用</span>}
                        {meta.ipConflict && <span className={`pill ${allowSharedExit ? 'muted' : 'warn'}`}
                          title={allowSharedExit ? '与另一个账号共用相同的出口 IP' : '与另一个账号使用了相同的出口 IP'}>
                          <ShieldAlert size={11} />{allowSharedExit ? '共用出口' : '同出口'}
                        </span>}
                      </div>
                      <div className="account-net-sub">
                        <span className="account-proxy-label" title={meta.proxy?.name}>{meta.proxy?.name || '直连'}</span>
                        {meta.effectiveIp && <button type="button" className="copy-inline mono" title="点击复制出口 IP"
                          onClick={() => copyText('acc-list-' + account.id, meta.effectiveIp!)}>
                          <span>{meta.effectiveIp}</span>
                          {copiedKey === 'acc-list-' + account.id ? <Check size={11} /> : <Copy size={11} />}
                        </button>}
                        {meta.drifted && <small className="check-failed">最新 {meta.proxy?.exitIp}</small>}
                      </div>
                    </div>
                    <div className="account-row-quota">
                        {used != null
                          ? <>
                            <div className="account-row-quota-head">
                              <strong>剩 {Math.max(0, 100 - used)}%</strong>
                              <small>已用 {used}%{account.review?.planName ? ` · ${account.review.planName}` : ''}</small>
                            </div>
                            <QuotaBar value={used} showHeader={false} />
                            {account.review?.quotaReset && <small className="quota-reset-line">重置：{formatDate(account.review.quotaReset)}</small>}
                          </>
                          : <span className="unrecorded">未更新</span>}
                        {extra && <div className="account-row-extra">
                          <div className="account-row-extra-head">
                            <span>额外额度{extra.neverExpires ? ' · 从不过期' : ''}</span>
                            <small title={extra.raw ?? extra.remaining ?? undefined}>
                              {extra.remaining || (extra.used != null ? `已用 ${extra.used}%` : extra.raw)}
                            </small>
                          </div>
                          {extra.used != null && <QuotaBar value={extra.used} showHeader={false} variant="extra" />}
                        </div>}
                        {account.review?.reviewAt && <small className={reviewDue(account.review, now) ? 'check-failed' : ''}>
                          {remaining(account.review.reviewAt, now)}
                        </small>}
                      </div>
                      <div className="account-row-actions">
                        <button className="button action sm" disabled={!!busy} onClick={() => void act('openEmbedded', { id: account.id }, '')}>
                          {isOpening ? <LoaderCircle size={14} className="spin" /> : <>{account.embedded ? '切换' : '打开'}<ArrowUpRight size={14} /></>}
                        </button>
                        <button className="icon-button outlined sm" disabled={!!busy} title="用外部浏览器打开"
                          aria-label={'用外部浏览器打开 ' + account.name} onClick={() => void act('openAccount', { id: account.id }, '')}><Monitor size={14} /></button>
                        {account.embedded && <button className="icon-button outlined sm" disabled={!!busy} title="关闭内嵌页面"
                          aria-label={'关闭内嵌页面 ' + account.name} onClick={() => void act('closeEmbedded', { id: account.id }, '')}><X size={14} /></button>}
                        {account.running && <button className="icon-button outlined sm" disabled={!!busy} title="关闭窗口"
                          aria-label={'关闭 ' + account.name} onClick={() => void act('closeAccount', { id: account.id }, '')}><Square size={14} /></button>}
                        <button type="button" className="icon-button outlined sm" disabled={!!busy} title="更新额度"
                          aria-label={'更新 ' + account.name + ' 的额度'} onClick={() => void act('refreshQuota', { id: account.id }, '')}>
                          <RotateCw size={14} className={refreshingQuotaId === account.id ? 'spin' : ''} />
                        </button>
                        <button type="button" className="icon-button outlined sm" disabled={!!busy} title="设置复查提醒"
                          aria-label={'设置 ' + account.name + ' 的复查提醒'} onClick={() => edit({ type: 'review', account })}>
                          <Clock size={14} />
                        </button>
                        <button className="icon-button outlined sm" disabled={!!busy} title="编辑账号"
                          aria-label={'编辑 ' + account.name} onClick={() => edit({ type: 'account', account })}><Pencil size={14} /></button>
                        <button type="button" className="icon-button outlined sm danger-icon" disabled={!!busy} title="移除账号"
                          aria-label={'移除 ' + account.name}
                          onClick={() => edit({ type: 'remove', entity: 'Account', id: account.id, name: account.name })}><Trash2 size={14} /></button>
                      </div>
                  </article>
                })}
              </div>
              : <div className="cards">{shownAccounts.map(account => {
                const meta = accountMeta.get(account.id)!
                const isOpening = openingId === account.id
                const extra = getExtraQuota(account.review)

                return (
                  <article className="card surface" key={account.id}>
                    <div className="card-top">
                      <div className="avatar muse-avatar"><MuseIcon size={22} /></div>
                      <div className="identity">
                        <h2 title={account.name}>{account.name}</h2>
                        <span>
                          <Monitor size={12} />{names[account.browser]}
                          {account.language && <span className="pill muted">{account.language}</span>}
                        </span>
                      </div>
                      <div className="card-top-actions">
                        <button type="button" className="icon-button" disabled={!!busy} title="编辑账号"
                          aria-label={'编辑 ' + account.name} onClick={() => edit({ type: 'account', account })}><Pencil size={16} /></button>
                        <button type="button" className="icon-button danger-icon" disabled={!!busy} title="移除账号"
                          aria-label={'移除 ' + account.name}
                          onClick={() => edit({ type: 'remove', entity: 'Account', id: account.id, name: account.name })}><Trash2 size={16} /></button>
                      </div>
                    </div>
                    <div className="card-pills">
                      <span className={`pill ${meta.statePill.tone}`}>
                        <span className={`status-dot ${meta.statePill.tone === 'online' ? 'online' : meta.statePill.tone === 'warn' ? 'suspended' : ''}`} />
                        {meta.statePill.label}
                      </span>
                      {account.review?.sessionState === 'needsLogin' && <span className="pill danger">需要登录</span>}
                      {account.review?.planName && <span className="pill accent">{account.review.planName}</span>}
                      {account.pinned && <span className="pill muted"><Pin size={11} />置顶</span>}
                      {account.group && <span className="pill accent" title={account.group}>{account.group}</span>}
                      {meta.proxy?.unavailable && <span className="pill danger">节点不可用</span>}
                      {meta.ipConflict && <span className={`pill ${allowSharedExit ? 'muted' : 'warn'}`}
                        title={allowSharedExit ? '与另一个账号共用相同的出口 IP' : '与另一个账号使用了相同的出口 IP'}>
                        <ShieldAlert size={12} />{allowSharedExit ? '共用出口 IP' : '同出口 IP'}
                      </span>}
                    </div>
                    {account.note && <p className="note">{account.note}</p>}
                    <dl>
                      <div><dt>网络</dt><dd title={meta.proxy?.name}>{meta.proxy ? meta.proxy.name : '直连（忽略系统代理）'}</dd></div>
                      {meta.effectiveIp && <div>
                        <dt>出口 IP</dt>
                        <dd>
                          <button type="button" className="copy-inline mono" title="点击复制出口 IP"
                            onClick={() => copyText('acc-' + account.id, meta.effectiveIp!)}>
                            <span>{meta.effectiveIp}</span>
                            {copiedKey === 'acc-' + account.id ? <Check size={12} /> : <Copy size={12} />}
                          </button>
                          {meta.drifted && <small className="check-failed ip-drift">最新检测 {meta.proxy?.exitIp}</small>}
                        </dd>
                      </div>}
                      {account.review?.reviewAt && <div>
                        <dt>复查提醒</dt>
                        <dd className={reviewDue(account.review, now) ? 'check-failed' : ''}>{remaining(account.review.reviewAt, now)}</dd>
                      </div>}
                    </dl>
                    {(account.review?.quotaUsed != null || extra) && <div className="card-quotas">
                      {account.review?.quotaUsed != null && <>
                        <QuotaBar value={account.review.quotaUsed} compact />
                        {account.review?.quotaReset && <small className="quota-reset-line">周额度重置：{formatDate(account.review.quotaReset)}</small>}
                      </>}
                      {extra && (extra.used != null
                        ? <QuotaBar value={extra.used} compact variant="extra"
                            label={extra.neverExpires ? '额外额度 · 从不过期' : '额外额度'}
                            detail={extra.remaining ?? undefined} />
                        : <div className="quota-extra-inline">
                            <span>额外额度{extra.neverExpires ? '（从不过期）' : ''}</span>
                            <small>{extra.remaining || extra.raw}</small>
                          </div>)}
                    </div>}
                    <div className="card-actions">
                      <button className="button action" disabled={!!busy} onClick={() => void act('openEmbedded', { id: account.id }, '')}>
                        {isOpening
                          ? <><LoaderCircle size={15} className="spin" />正在打开…</>
                          : <>{account.embedded ? '切换到账号' : '打开 Muse'}<ArrowUpRight size={16} /></>}
                      </button>
                      <button className="icon-button outlined" disabled={!!busy} title="用外部浏览器打开"
                        aria-label={'用外部浏览器打开 ' + account.name} onClick={() => void act('openAccount', { id: account.id }, '')}><Monitor size={15} /></button>
                      {account.embedded && <button className="icon-button outlined" disabled={!!busy} title="关闭内嵌页面"
                        aria-label={'关闭内嵌页面 ' + account.name} onClick={() => void act('closeEmbedded', { id: account.id }, '')}><X size={15} /></button>}
                      {account.running && <button className="icon-button outlined" disabled={!!busy} title="关闭窗口" aria-label={'关闭 ' + account.name}
                        onClick={() => void act('closeAccount', { id: account.id }, '')}><Square size={15} /></button>}
                      <button type="button" className="icon-button outlined" disabled={!!busy} title="更新额度"
                        aria-label={'更新 ' + account.name + ' 的额度'} onClick={() => void act('refreshQuota', { id: account.id }, '')}>
                        <RotateCw size={15} className={refreshingQuotaId === account.id ? 'spin' : ''} />
                      </button>
                      <button type="button" className="icon-button outlined" disabled={!!busy} title="设置复查提醒"
                        aria-label={'设置 ' + account.name + ' 的复查提醒'} onClick={() => edit({ type: 'review', account })}>
                        <Clock size={15} />
                      </button>
                    </div>
                  </article>
                )
              })}</div>}
        </> })()}

        {data && tab === 'skills' && <nav className="skill-sections" aria-label="Skill 页面">
          <button type="button" className={skillSection === 'community' ? 'button active' : 'button'}
            aria-pressed={skillSection === 'community'} onClick={() => setSkillSection('community')}><Sparkles size={16} />社区发现</button>
          <button type="button" className={skillSection === 'local' ? 'button active' : 'button'}
            aria-pressed={skillSection === 'local'} onClick={() => setSkillSection('local')}><FolderOpen size={16} />我的仓库</button>
        </nav>}
        {data && tab === 'skills' && skillSection === 'community' &&
          <SkillCommunity loadRepos={loadCommunityRepos} openSource={url => void act('openCommunitySource', { url }, '')}
            useSkill={(name, url) => useSkill({ name, url })} busy={!!busy} />}
        {data && tab === 'skills' && skillSection === 'local' && <>
          <form className="surface github-import" onSubmit={event => {
            event.preventDefault()
            const url = String(new FormData(event.currentTarget).get('githubUrl') ?? '').trim()
            if (url && !busy) void act('importGitHubSkills', { url }, '')
          }}>
            <label className="field">
              <span><Github size={16} />从 GitHub 导入</span>
              <input aria-label="GitHub 链接" type="url" name="githubUrl" required maxLength={2048}
                placeholder="粘贴公开仓库、文件夹或 SKILL.md 的链接" disabled={!!busy} />
            </label>
            <button className="button primary" disabled={!!busy}>
              {busy === 'importGitHubSkills' ? <><LoaderCircle className="spin" size={16} />导入中…</> : <><Download size={16} />导入 GitHub Skill</>}
            </button>
          </form>
          {skills.length === 0
            ? <Empty icon={<Sparkles size={25} />} title="还没有 Skill"
                text="导入公开仓库时，会自动查找其中的 SKILL.md 技能包。" />
            : <>
              <div className="toolbar">
                <div className="summary">
                  共 <strong>{shownSkills.length}</strong> / {skills.length} 个 Skill
                  <button type="button" className="button sm" disabled={!!busy} onClick={() => void act('openSkillsDir', {}, '')}>
                    <FolderOpen size={14} />打开目录
                  </button>
                </div>
                <div className="toolbar-controls">
                  {allSkillTags.length > 0 && <div className="filter-pills" role="group" aria-label="按标签筛选 Skill">
                    <button type="button" className={skillTag === 'all' ? 'filter-pill active' : 'filter-pill'}
                      onClick={() => setSkillTag('all')}>全部</button>
                    {allSkillTags.map(tag => <button key={tag} type="button"
                      className={skillTag === tag ? 'filter-pill active' : 'filter-pill'}
                      onClick={() => setSkillTag(tag)}>{tag}</button>)}
                  </div>}
                  <label className="search"><Search size={16} /><input aria-label="搜索 Skill 名称、标签或来源"
                    placeholder="搜索名称、标签或来源"
                    value={skillSearch} onChange={event => setSkillSearch(event.target.value)} /></label>
                </div>
              </div>
              {shownSkills.length === 0
                ? <div className="surface loading">没有匹配的 Skill。<button type="button" className="button sm"
                    onClick={() => { setSkillSearch(''); setSkillTag('all') }}>清除筛选</button></div>
                : <div className="skill-grid">
                  {shownSkills.map(skill => <article className="surface skill-card" key={skill.id}>
                    <div className="skill-card-head">
                      <h2 title={skill.name}>{skill.name}</h2>
                      <span className={skill.kind === 'bundle' ? 'pill accent' : 'pill muted'}>
                        {skill.kind === 'bundle' ? `技能包 · ${skill.fileCount} 个文件` : skill.entryFile}
                      </span>
                    </div>
                    <small className="skill-meta">{formatBytes(skill.sizeBytes)} · 更新于 {formatDate(skill.updatedAt)}</small>
                    {skill.githubSource && <button type="button" className="button sm skill-source"
                      title={skill.githubSource.path} aria-label={'复制 GitHub 来源 ' + skill.name}
                      onClick={() => copyText('skill-source-' + skill.id, skill.githubSource!.url)}>
                      {copiedKey === 'skill-source-' + skill.id ? <><Check size={13} />已复制来源</> : <><Github size={13} />{skill.githubSource.repo}</>}
                    </button>}
                    <p className="skill-preview">{skill.description || skill.preview || '暂无正文内容'}</p>
                    {skill.tags.length > 0 && <div className="skill-tags">
                      {skill.tags.map(tag => <span key={tag} className="pill muted sm">{tag}</span>)}
                    </div>}
                    <div className="skill-actions">
                      <button type="button" className="button sm action" disabled={!!busy}
                        aria-label={`在 Muse 中使用 ${skill.name}`}
                        onClick={() => useSkill({ name: skill.name, skillId: skill.id })}>在 Muse 中使用</button>
                      <button type="button" className="button sm action" disabled={!!busy}
                        onClick={() => void copySkillBody(skill.id, skill.name)}>
                        {copiedKey === 'skill-body-' + skill.id ? <Check size={13} /> : <Copy size={13} />}
                        {copiedKey === 'skill-body-' + skill.id ? '已复制' : '复制内容'}
                      </button>
                      <button type="button" className="button sm" disabled={!!busy}
                        onClick={() => copyText('skill-path-' + skill.id, skill.path)}>
                        {copiedKey === 'skill-path-' + skill.id ? <Check size={13} /> : <Copy size={13} />}
                        {copiedKey === 'skill-path-' + skill.id ? '已复制路径' : '复制路径'}
                      </button>
                      <button type="button" className="button sm" disabled={!!busy} title="在资源管理器中定位文件，方便拖入 Muse 上传"
                        onClick={() => void act('revealSkill', { id: skill.id }, '')}>
                        <FolderOpen size={13} />定位文件
                      </button>
                      <button type="button" className="icon-button outlined sm" disabled={!!busy} title="编辑 Skill"
                        aria-label={'编辑 ' + skill.name} onClick={() => void openSkillEditor(skill.id)}>
                        <Pencil size={13} />
                      </button>
                      <button type="button" className="icon-button outlined sm" disabled={!!busy} title="导出 Markdown"
                        aria-label={'导出 ' + skill.name} onClick={() => void act('exportSkill', { id: skill.id }, '')}>
                        <Download size={13} />
                      </button>
                      <button type="button" className="icon-button outlined sm danger-icon" disabled={!!busy} title="移除 Skill"
                        aria-label={'移除 ' + skill.name}
                        onClick={() => edit({ type: 'removeSkill', id: skill.id, name: skill.name })}>
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </article>)}
                </div>}
            </>}
        </>}

        {data && tab === 'proxies' && <>
          <section className="surface clash-panel">
            <div className="clash-title">
              <h2>{sources.length ? `Clash 订阅（${sources.length}）` : 'Clash 节点'}</h2>
              {sources.length > 0 && <div className="clash-controls">
                <button className="button" disabled={!!busy} onClick={() => void act('syncClash', {}, '')}>
                  {sources.length > 1 ? '全部同步' : '同步'}
                </button>
                <button className="button" disabled={!!busy} aria-expanded={clashExpanded}
                  onClick={() => setClashExpanded(!clashExpanded)}>{clashExpanded ? '收起' : '添加订阅或筛选'}</button>
              </div>}
            </div>
            {sources.length > 0 && <div className="clash-sources">
              {sources.map(source => {
                const filters = [source.filter && `含 ${source.filter}`, source.exclude && `排 ${source.exclude}`].filter(Boolean).join(' · ')
                return <div className="clash-source-row" key={source.path}>
                  <div className="clash-source-meta">
                    <strong title={source.path}>{source.label}</strong>
                    <span>{source.count} 条{filters ? ` · ${filters}` : ''}</span>
                  </div>
                  <div className="clash-controls">
                    <button className="button" disabled={!!busy} onClick={() => void act('syncClash', { source: source.path }, '')}>同步</button>
                    <button className="icon-button" disabled={!!busy} aria-label={'移除订阅 ' + source.label}
                      onClick={() => edit({ type: 'removeSource', source: source.path, label: source.label, count: source.count })}><Trash2 size={15} /></button>
                  </div>
                </div>
              })}
            </div>}
            {(sources.length === 0 || clashExpanded) && <>
            <p className="hint">可多次导入不同订阅并存，例如同时导入「住宅」和「机场」。</p>
            {profiles.length > 0 && <label className="field">Clash Verge 订阅
              <select value={profile} onChange={event => setProfile(event.target.value)}>
                <option value="">选择已下载的订阅</option>
                {profiles.map(item => <option key={item.path} value={item.path}>{item.name}</option>)}
              </select>
            </label>}
            <div className="filter-fields">
              <label className="field">包含任一关键词
                <input value={clashFilter} onChange={event => setClashFilter(event.target.value)} placeholder="例如 美国 | 日本" />
              </label>
              <label className="field">排除任一关键词
                <input value={clashExclude} onChange={event => setClashExclude(event.target.value)} placeholder="例如 测试 | 备用" />
              </label>
            </div>
            <div className="backup-actions">
              {profiles.length > 0 && <button className="button primary" disabled={!!busy || !profile}
                onClick={() => void act('importClash', { profile, ...importFilters }, '订阅已导入。')}>导入所选订阅</button>}
              <button className={profiles.length ? 'button' : 'button primary'} disabled={!!busy}
                onClick={() => void act('importClash', importFilters, 'Clash 节点已导入。')}>导入 Clash YAML</button>
            </div>
            </>}
          </section>
          {!!proxies.length && <div className="proxy-controls-stack">
            {(sources.length > 1 || (sources.length >= 1 && manualProxyCount > 0)) && <div className="filter-pills" role="group" aria-label="按订阅来源筛选">
              <button type="button" className={sourceFilter === 'all' ? 'filter-pill active' : 'filter-pill'}
                onClick={() => setSourceFilter('all')}>全部来源 <span>{proxies.length}</span></button>
              {sources.map(source => <button key={source.path} type="button"
                className={sourceFilter.toLowerCase() === source.path.toLowerCase() ? 'filter-pill active' : 'filter-pill'}
                onClick={() => setSourceFilter(source.path)}>{source.label} <span>{source.count}</span></button>)}
              {manualProxyCount > 0 && <button type="button"
                className={sourceFilter === 'manual' ? 'filter-pill active' : 'filter-pill'}
                onClick={() => setSourceFilter('manual')}>手动代理 <span>{manualProxyCount}</span></button>}
            </div>}
            <div className="toolbar proxy-toolbar">
              <div className="filter-pills" role="group" aria-label="按状态筛选代理">
                {([
                  ['all', '全部'],
                  ['healthy', '已连通'],
                  ['duplicate', '同出口 IP'],
                  ['unbound', '未绑定'],
                  ['failed', '检测失败'],
                ] as const).map(([key, label]) => (
                  <button key={key} type="button"
                    className={proxyFilter === key ? 'filter-pill active' : 'filter-pill'}
                    onClick={() => setProxyFilter(key)}>{label} <span>{proxyFilterCounts[key]}</span></button>
                ))}
              </div>
              <label className="search"><Search size={16} /><input aria-label="搜索代理或节点" placeholder="搜索代理或节点"
                value={proxySearch} onChange={event => setProxySearch(event.target.value)} /></label>
            </div>
            <div className="toolbar proxy-actions-bar">
              <div className="summary">
                显示 <strong>{shownProxies.length}</strong> / {proxies.length} 条
                {exitGroups.size > 0 && <><span className="dot-separator" />{exitGroups.size} 个独立出口</>}
              </div>
              <div className="proxy-bulk-actions">
                <button type="button"
                  className={allowSharedExit ? 'button shared-exit-toggle active' : 'button shared-exit-toggle'}
                  aria-pressed={allowSharedExit}
                  title={allowSharedExit ? '已允许多个账号共用同一出口 IP（点击恢复严格独享）' : '默认禁止多账号同出口 IP；若机场节点共用同一出口，点击开启'}
                  disabled={!!busy}
                  onClick={() => void updateUi({ allowSharedExit: !allowSharedExit })}>
                  <ShieldAlert size={14} />{allowSharedExit ? '已允许共用出口 IP' : '允许共用出口 IP'}
                </button>
                <button className="button" disabled={!!busy || !proxies.some(item => !item.unavailable)}
                  onClick={() => void act('checkAllProxies', {}, '')}>{busy === 'checkAllProxies'
                    ? progress ? `检测中 ${progress.done} / ${progress.total}` : '检测中…' : '检测全部出口'}</button>
                {(['failed', 'duplicate', 'unbound'] as const).map(mode => {
                  const count = mode === 'duplicate' ? duplicateCleanCount
                    : proxies.filter(proxy => !proxy.assignedTo && (mode === 'unbound' || failed(proxy))).length
                  const label = mode === 'failed' ? '清理失败项' : mode === 'duplicate' ? '出口 IP 去重' : '清理未绑定'
                  return <button className="button" key={mode} disabled={!!busy || !count}
                    onClick={() => edit({ type: 'clean', mode, count })}>{count > 0 ? `${label} (${count})` : label}</button>
                })}
              </div>
            </div>
          </div>}
          {proxies.length === 0 ? <Empty icon={<Network size={27} />} title="添加代理后即可绑定账号"
            text="支持带账密的 HTTP、SOCKS5 代理，也支持本机代理端口。"
            action={<button className="button primary" onClick={() => edit({ type: 'proxy' })}><Plus size={17} />添加代理</button>} />
            : shownProxies.length === 0 ? <div className="surface loading">没有符合条件的代理。</div>
            : <div className="surface proxy-list">
              {shownProxies.map(proxy => {
                const sameExitCount = proxy.exitIp && !proxy.unavailable ? (exitCounts.get(proxy.exitIp) ?? 0) : 0
                return <article key={proxy.id} className="proxy-row">
                  <div className="mini-mark"><Globe2 size={19} /></div>
                  <div className="proxy-name">
                    <h2>{proxy.name}</h2>
                    <div className="proxy-badges">
                      {proxy.scheme === 'clash'
                        ? <span className="pill accent">{proxy.sourceLabel || 'Clash 节点'}</span>
                        : <>
                          <span className="pill muted">{proxy.scheme === 'socks5h' ? 'SOCKS5' : proxy.scheme.toUpperCase()}</span>
                          <span className="mono">{`${proxy.host?.includes(':') ? '[' + proxy.host + ']' : proxy.host}:${proxy.port}`}</span>
                        </>}
                      {proxy.unavailable && <span className="pill danger">YAML 中缺失</span>}
                      {proxy.museCheck && <span className={proxy.museCheck.ok ? 'pill online' : 'pill danger'} title={formatDate(proxy.museCheck.at)}>
                        {proxy.museCheck.ok ? 'Muse 可达' : 'Muse 检查失败'}
                      </span>}
                    </div>
                  </div>
                  <div className="proxy-detail">
                    <span className={proxy.assignedTo ? 'pill online' : 'pill muted'}>
                      {proxy.assignedTo ? `已绑定 · ${proxy.assignedTo}` : '未绑定'}
                    </span>
                    <small>{proxy.scheme === 'clash' ? 'Clash 节点' : proxy.authenticated ? '已加密凭据' : '无需认证'}</small>
                  </div>
                  <div className="proxy-detail" title={proxy.checkedAt ? new Date(proxy.checkedAt).toLocaleString() : undefined}>
                    {proxy.exitIp
                      ? <div className="ip-copy-row">
                          <span className="mono">{proxy.exitIp}</span>
                          <button type="button" className="copy-inline" aria-label={'复制出口 IP ' + proxy.exitIp} title="复制出口 IP"
                            onClick={() => copyText('proxy-' + proxy.id, proxy.exitIp!)}>
                            {copiedKey === 'proxy-' + proxy.id ? <Check size={12} /> : <Copy size={12} />}
                          </button>
                        </div>
                      : <span>尚未检测</span>}
                    <div className="proxy-badges">
                      <small>出口 IP</small>
                      {sameExitCount > 1 && <span className="pill warn">同出口 ×{sameExitCount}</span>}
                      {proxy.latencyMs != null && !proxy.exitError && !proxy.unavailable &&
                        <span className={`pill ${proxy.latencyMs < 250 ? 'online' : proxy.latencyMs < 650 ? 'warn' : 'danger'}`}
                          title="通过此节点请求出口检测服务的 HTTPS 耗时">{proxy.latencyMs} ms</span>}
                    </div>
                    {proxy.exitError && <small className="check-failed">{proxy.exitError}</small>}
                  </div>
                  <button className="button" disabled={!!busy || proxy.unavailable} onClick={() => void act('checkProxy', { id: proxy.id }, '已更新出口 IP。')}>检测出口</button>
                  {proxy.scheme === 'clash'
                    ? <button className="icon-button" disabled={!!busy || !!proxy.assignedTo} aria-label={'移除 ' + proxy.name}
                      onClick={() => edit({ type: 'remove', entity: 'Proxy', id: proxy.id, name: proxy.name })}><Trash2 size={16} /></button>
                    : <button className="icon-button" aria-label={'编辑 ' + proxy.name} onClick={() => edit({ type: 'proxy', proxy })}><Pencil size={16} /></button>}
                </article>
              })}
            </div>}
          <div className="support-note"><CircleHelp size={16} />{allowSharedExit ? '已开启共用出口模式：多账号可共用同一节点或同一出口 IP，各自仍保留独立浏览器环境。' : '默认每条代理和每个出口 IP 仅绑定一个账号；如需共用可在上方开启「允许共用出口 IP」。'}</div>
        </>}

        {data && tab === 'settings' && <><form className="surface settings" ref={browserForm} onSubmit={event => {
          event.preventDefault()
          void act('saveBrowsers', Object.fromEntries(new FormData(event.currentTarget)), '浏览器设置已保存。')
        }}>
          {data.browsers.map(browser => (
            <div className="browser-setting" key={browser.kind}>
              <div className="browser-title"><Monitor size={18} /><h2>{names[browser.kind]}</h2>
                <span className={browser.available ? 'pill online browser-status' : 'pill muted browser-status'}>
                  <span className={browser.available ? 'status-dot online' : 'status-dot'} />{browser.available ? '可用' : '未检测到'}
                </span>
              </div>
              <div className="browse-field">
                <label className="field">程序路径
                  <input name={browser.kind} defaultValue={browser.custom} placeholder="留空时自动检测" />
                </label>
                <button type="button" className="button" disabled={!!busy} onClick={() => void browseBrowser(browser.kind)}>浏览…</button>
              </div>
              {!browser.custom && browser.path && <p className="hint">自动检测到 {browser.path}</p>}
            </div>
          ))}
          <button className="button primary" disabled={!!busy}>保存设置</button>
        </form>
          <section className="surface settings performance-setting">
            <div><h2>省内存模式</h2>
              <p className="hint">开启后只保留当前账号页面。后台页面切回时会重新加载，未发送草稿和运行中任务会保留。</p>
            </div>
            <button type="button" className="button" aria-pressed={!!data.ui?.singleAccountMode}
              onClick={() => void updateUi({ singleAccountMode: !data.ui?.singleAccountMode })}>
              <Power size={15} />{data.ui?.singleAccountMode ? '省内存模式已开启' : '开启省内存模式'}
            </button>
          </section>
          <section className="surface settings backup-panel">
            <h2>Mihomo 与出站网络</h2>
            <p className="hint">{data.clash.core || '未检测到 Mihomo 内核'}</p>
            {network && <div className="network-pill-row">
              {network.tun
                ? network.interface
                  ? <span className="pill online"><span className="status-dot online" />TUN 已适配 · 节点出站网卡 {network.interface}</span>
                  : <span className="pill danger">TUN 已启用，未找到物理默认路由</span>
                : <span className="pill muted">未检测到 Mihomo TUN，节点使用系统默认路由</span>}
            </div>}
            <div className="backup-actions">
              <button className="button" disabled={!!busy} onClick={() => void act('selectMihomo', {}, 'Mihomo 路径已保存。')}>浏览内核…</button>
              <button className="button" disabled={!!busy} onClick={() => void act('openDataDir', {}, '')}>打开数据目录</button>
            </div>
          </section>
          <section className="surface settings backup-panel">
            <h2>工作区备份</h2>
            <p className="hint">当前 Windows 用户可恢复账号、代理和额度记录。浏览器配置目录和 Muse 登录凭据单独保留。</p>
            <div className="backup-actions">
              <button className="button primary" disabled={!!busy} onClick={() => void act('exportBackup', {}, '')}>导出加密备份</button>
              <button className="button" disabled={!!busy} onClick={() => edit({ type: 'restore' })}>恢复备份</button>
            </div>
          </section>
        </>}
      </main>

      {skillTarget && <Modal onClose={() => setSkillTarget(null)}>
        <header className="modal-heading">
          <h2 id="dialog-title">选择 Muse 账号</h2>
          <button type="button" className="icon-button" aria-label="关闭弹窗" onClick={() => setSkillTarget(null)}><X size={20} /></button>
        </header>
        <div className="modal-body">
          <p className="hint">将「{skillTarget.name}」填入所选账号的对话草稿。</p>
          <div className="skill-account-picker">
            {accounts.map(account => <button key={account.id} className="button" type="button"
              onClick={() => openWithSkill(skillTarget, account.id)}><MuseIcon size={16} />{account.name}</button>)}
          </div>
        </div>
      </Modal>}
      {quickOpen && !editor && <Modal onClose={closeQuickPicker}>
        <header className="modal-heading"><h2 id="dialog-title">快速切号</h2>
          <button type="button" className="icon-button" aria-label="关闭搜索" onClick={closeQuickPicker}><X size={18} /></button>
        </header>
        {quickPicker}
      </Modal>}
      {editor && data && <Modal wide={editor.type === 'context' || editor.type === 'skill'} onClose={() => { if (!busy) setEditor(null) }}>
        <form className="modal-form" onSubmit={submitEditor}>
          <header className="modal-heading">
            <h2 id="dialog-title">{editor.type === 'clean' ? '确认批量清理' : (editor.type === 'remove' || editor.type === 'removeSource' || editor.type === 'removeSkill') ? '确认移除'
              : editor.type === 'restore' ? '恢复工作区'
              : editor.type === 'resetProfile' ? '重置账号环境'
              : editor.type === 'context' ? '导出上下文'
              : editor.type === 'review' ? '设置复查提醒'
              : editor.type === 'skill' ? (editor.skill?.id ? '编辑 Skill' : '新建 Skill')
              : editor.type === 'account' ? editor.account ? '编辑账号' : '添加账号'
              : editor.proxy ? '编辑代理' : '添加代理'}</h2>
            <button type="button" className="icon-button" aria-label="关闭弹窗" disabled={!!busy} onClick={() => setEditor(null)}><X size={20} /></button>
          </header>
          <div className="modal-body">
          {editor.type === 'restore' && <p className="remove-text">恢复会替换当前工作区设置，并自动保存恢复前的加密副本。请先关闭账号浏览器窗口。</p>}
          {editor.type === 'resetProfile' && <p className="remove-text">归档「{editor.account.name}」的 WebView2、Chrome 和 Edge 本地配置。请先关闭该账号的所有窗口。下次打开需要重新登录。</p>}
          {editor.type === 'context' && <>
            <label className="field">上下文内容
              <textarea ref={contextTextRef} name="text" required rows={12} defaultValue={editor.text}
                placeholder="粘贴要带到下一个账号的对话片段或总结" />
            </label>
            <p className="hint">检查并编辑选中文字，保存后可在下一个账号的对话中上传 Markdown 附件，或直接存入 Skill 仓库。</p>
          </>}
          {editor.type === 'skill' && <>
            <label className="field">名称<input name="name" required maxLength={64} defaultValue={editor.skill?.name ?? ''} placeholder="例如 深度代码审查" autoFocus /></label>
            <label className="field">简介<input name="description" maxLength={200} defaultValue={editor.skill?.description ?? ''} placeholder="说明用途或触发场景（可选）" /></label>
            <label className="field">标签<input name="tags" defaultValue={(editor.skill?.tags ?? []).join(', ')} placeholder="用逗号分隔，例如 写作, 代码审查" /></label>
            <label className="field">Markdown 正文
              <textarea name="body" rows={12} className="skill-editor-textarea" defaultValue={editor.skill?.body ?? ''}
                placeholder="编写技能指令、提示词模板或工作流步骤（支持 Markdown）" />
            </label>
            {editor.skill && editor.skill.files.length > 1 && <p className="hint">
              技能包内共 {editor.skill.fileCount} 个文件：{editor.skill.files.join('、')}（当前编辑入口 {editor.skill.entryFile}）。
            </p>}
          </>}
          {editor.type === 'removeSkill' && <p className="remove-text">
            移除 Skill「{editor.name}」？将从本地 MuseDeskData/skills 目录永久删除该技能文件。
          </p>}
          {editor.type === 'clean' && <p className="remove-text">{editor.mode === 'duplicate'
            ? `将移除 ${editor.count} 条同出口 IP 且未绑定的重复代理，每个出口 IP 会保留 1 条（已绑定节点不受影响）。`
            : `将移除 ${editor.count} 条${editor.mode === 'failed' ? '检测失败且未绑定的' : '未绑定的'}代理。此操作针对整个代理池，已绑定的节点会保留。`}</p>}
          {editor.type === 'removeSource' && <p className="remove-text">移除订阅「{editor.label}」及其 {editor.count} 条节点？</p>}
          {editor.type === 'review' && <>
            <p className="hint">{editor.account.name} · 周额度、登录状态和重置时间由「更新」自动读取；此处仅设置本地复查提醒，留空可清除。</p>
            <label className="field">下次复查时间（本机时间）<input name="reviewAt" type="datetime-local" autoFocus
              defaultValue={localInput(editor.account.review?.reviewAt)} /></label>
          </>}
          {editor.type === 'account' && <>
            <label className="field">账号名称<input name="name" required maxLength={48} defaultValue={editor.account?.name} placeholder="例如 工作账号" autoFocus /></label>
            <label className="field">备注<input name="note" maxLength={120} defaultValue={editor.account?.note} placeholder="可选" /></label>
            <div className="account-organization-fields">
              <label className="field">分组<input name="group" maxLength={24} defaultValue={editor.account?.group} list="account-groups" placeholder="可选" /></label>
              <datalist id="account-groups">{groups.map(group => <option key={group} value={group} />)}</datalist>
              <label className="account-pin-field"><input type="checkbox" name="pinned" defaultChecked={editor.account?.pinned} />置顶账号</label>
            </div>
            <label className="field">浏览器<select name="browser" defaultValue={editor.account?.browser ?? data.browsers.find(item => item.available)?.kind ?? 'edge'}>
              {data.browsers.map(browser => <option key={browser.kind} value={browser.kind}>{names[browser.kind]}{browser.available ? '' : '（未检测到）'}</option>)}
            </select></label>
            {proxies.length > 0 && <label className="field">搜索可用代理或节点
              <input value={accountProxySearch} onChange={event => setAccountProxySearch(event.target.value)} placeholder="按名称或出口 IP 搜索" />
            </label>}
            <label className="field">网络<select name="proxyId" value={selectedProxy} onChange={event => setSelectedProxy(event.target.value)}>
              <option value="">直连（忽略系统代理）</option>
              {selectedProxy === '__auto__' && <option value="__auto__">保存时自动分配最快可用节点</option>}
              {(['clash', 'manual'] as const).map(group => {
                const choices = proxies.filter(proxy => (group === 'clash') === (proxy.scheme === 'clash') &&
                  canChooseProxy(proxy, editor.account) &&
                  (proxy.id === selectedProxy || [proxy.name, proxy.exitIp].join(' ').toLowerCase().includes(accountProxySearch.trim().toLowerCase())))
                return choices.length > 0 && <optgroup key={group} label={group === 'clash' ? 'Clash 节点' : '手动代理'}>
                  {choices.map(proxy => <option value={proxy.id} key={proxy.id}>
                    {sources.length > 1 && proxy.sourceLabel ? `[${proxy.sourceLabel}] ` : ''}{proxy.name}{proxy.unavailable ? '（不可用）' : ''}
                    {proxy.exitIp ? ' · ' + proxy.exitIp : ''}{proxy.latencyMs != null ? ` · ${proxy.latencyMs} ms` : ''}
                    {proxy.assignedTo && proxy.id !== editor.account?.proxyId ? ` · 已绑 ${proxy.assignedTo}` : ''}
                    {proxy.exitIp && (exitCounts.get(proxy.exitIp) ?? 0) > 1 ? '（同出口）' : ''}</option>)}
                </optgroup>
              })}
            </select></label>
            {proxies.length > 0 && <button type="button" className="button auto-proxy-button"
              disabled={!!busy || editor.account?.running || editor.account?.embedded}
              onClick={() => setSelectedProxy('__auto__')}>自动分配最快可用节点</button>}
            {!allowSharedExit && proxies.some(healthy) && !proxies.some(proxy => healthy(proxy) && canChooseProxy(proxy, editor.account)) &&
              <p className="hint">当前独立出口已全部占用；若机场节点共用同一出口 IP，可在「IP 与代理池」开启「允许共用出口 IP」。</p>}
            <label className="field">浏览器语言<select name="language" defaultValue={editor.account?.language ?? ''}>
              {Object.entries(languages).map(([code, label]) => <option value={code} key={code}>{label}</option>)}
            </select></label>
            {(editor.account?.running || editor.account?.embedded) && <p className="hint">切换浏览器、代理或语言前，请先关闭该账号的窗口。</p>}
          </>}
          {editor.type === 'proxy' && <>
            <label className="field">代理名称<input name="name" required maxLength={48} defaultValue={editor.proxy?.name} placeholder="例如 公司网络" autoFocus /></label>
            <label className="field">代理地址<input name="endpoint" required={!editor.proxy} type="password" autoComplete="off"
              placeholder={editor.proxy ? '留空保留现有地址及凭据' : 'socks5://用户名:密码@主机:端口'} /></label>
            <p className="hint">HTTP 和 SOCKS5 支持 URL 格式，也可以填写本机地址如 127.0.0.1:7890。凭据仅保存在本机。</p>
          </>}
          {editor.type === 'remove' && (() => {
            const targetAccount = editor.entity === 'Account' ? accounts.find(item => item.id === editor.id) : undefined
            const targetActive = !!(targetAccount && (targetAccount.embedded || targetAccount.running))
            return <p className="remove-text">移除「{editor.name}」？
              {editor.entity === 'Account' && (targetActive
                ? ' 将先关闭该账号已打开的页面，再删除本地浏览器配置、登录数据及环境重置存档。'
                : ' 此操作会删除本地浏览器配置、登录数据及环境重置存档。')}</p>
          })()}
          </div>
          {dialogError && <div className="notice error" role="alert">{dialogError}</div>}
          <footer className="modal-footer">
            <div className="modal-footer-left">
              {editor.type === 'context' && <button type="button" className="button" disabled={!!busy}
                onClick={() => edit({
                  type: 'skill',
                  skill: {
                    id: '', name: '', description: '', tags: [], kind: 'file', entryFile: '', path: '', dirPath: '',
                    fileCount: 1, sizeBytes: 0, updatedAt: '', preview: '',
                    body: contextTextRef.current?.value ?? editor.text, raw: '', files: [],
                  },
                })}>存到 Skill 仓库</button>}
              {editor.type === 'review' && editor.account.review?.reviewAt &&
                <button type="button" className="button ghost" disabled={!!busy}
                  onClick={() => void act('saveAccountReview', {
                    id: editor.account.id,
                    sessionState: editor.account.review?.sessionState ?? 'unknown',
                    quotaUsed: editor.account.review?.quotaUsed ?? null,
                    quotaReset: editor.account.review?.quotaReset ?? null,
                    reviewAt: null,
                  }, '复查提醒已清除。', true)}>清除提醒</button>}
              {editor.type === 'account' && editor.account && <>
                <button type="button" className="button ghost" disabled={!!busy || editor.account.running || editor.account.embedded}
                  onClick={() => edit({ type: 'resetProfile', account: editor.account! })}>重置环境</button>
                <button type="button" className="button danger ghost" disabled={!!busy}
                  onClick={() => edit({ type: 'remove', entity: 'Account', id: editor.account!.id, name: editor.account!.name })}><Trash2 size={15} />移除账号</button>
              </>}
              {editor.type === 'proxy' && editor.proxy &&
                <button type="button" className="button danger ghost" disabled={!!busy}
                  onClick={() => edit({ type: 'remove', entity: 'Proxy', id: editor.proxy!.id, name: editor.proxy!.name })}><Trash2 size={15} />移除代理</button>}
            </div>
            <div className="modal-footer-right">
              <button type="button" className="button cancel" disabled={!!busy} onClick={() => setEditor(null)}>取消</button>
              <button className={editor.type === 'remove' || editor.type === 'removeSource' || editor.type === 'removeSkill' || editor.type === 'clean' || editor.type === 'resetProfile' ? 'button remove' : 'button primary'} disabled={!!busy}>
                {editor.type === 'remove' || editor.type === 'removeSource' || editor.type === 'removeSkill' || editor.type === 'clean' ? '确认移除'
                  : editor.type === 'restore' ? '选择备份文件' : editor.type === 'resetProfile' ? '归档并重置'
                  : editor.type === 'context' ? '另存为 Markdown' : '保存'}
              </button>
            </div>
          </footer>
        </form>
      </Modal>}
    </div>
  )
}

function QuotaBar({ value, compact = false, showHeader = true, label, detail, variant = 'weekly' }: {
  value: number; compact?: boolean; showHeader?: boolean; label?: string; detail?: string; variant?: 'weekly' | 'extra'
}) {
  const pct = Math.max(0, Math.min(100, value))
  const tone = pct >= 85 ? 'danger' : pct >= 60 ? 'warn' : variant === 'extra' ? 'extra' : 'online'
  const barLabel = label ?? (variant === 'extra' ? '额外额度' : '已用周额度')
  return (
    <div className={compact ? 'quota-meter compact' : 'quota-meter'}>
      {showHeader && <div className="quota-meter-head">
        <span>
          {variant === 'extra'
            ? `${barLabel}${detail ? ` · ${detail}` : ` · 剩 ${Math.round(Math.max(0, 100 - pct))}%`}`
            : `${label ?? '周额度'} · 剩 ${Math.round(Math.max(0, 100 - pct))}%`}
        </span>
        <strong>{variant === 'extra' ? `已用 ${value}%` : `${value}%`}</strong>
      </div>}
      <div className="quota-bar" role="progressbar" aria-label={barLabel} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={`quota-bar-fill ${tone}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

function Empty({ icon, title, text, action }: { icon: ReactNode; title: string; text: string; action?: ReactNode }) {
  return <section className="empty surface"><div className="empty-mark">{icon}</div><h2>{title}</h2><p>{text}</p>{action}</section>
}

function Modal({ children, onClose, wide = false }: { children: ReactNode; onClose: () => void; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return <dialog ref={ref} className={wide ? 'modal-wide' : undefined} aria-labelledby="dialog-title"
    onCancel={event => { event.preventDefault(); onClose() }}>{children}</dialog>
}

createRoot(document.getElementById('root')!).render(<App />)
