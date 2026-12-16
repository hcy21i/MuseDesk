import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ChevronRight, Star, Bookmark, Camera, History, ArrowLeft, ArrowRight, ArrowUpDown, ArrowUpRight, Bell, Check,
  CircleHelp, Clock, Copy, Download, FileText, FolderOpen, FolderPlus, Github, Globe2, Layers3, LayoutGrid, List,
  LoaderCircle, Monitor, Moon, Network, Ellipsis, Pencil, Pin, Plus, Power, RotateCw, Search,
  Settings2, ShieldAlert, Sparkles, Square, Sun, Trash2, Upload, X,
} from 'lucide-react'
import { SkillCommunity, type CommunityRepo } from './skill-community'
import { request, ExitChangeError } from './bridge'
import { Projects, Maintenance, Gate, type Project } from './management'
import { LockKeyhole, PanelsTopLeft } from 'lucide-react'
import { AccountMenu, Inbox, QuotaCenter, type EventItem } from './dashboard'
import { ChartColumn, GripVertical } from 'lucide-react'
import { Windows, Modes, type Mode } from './windows'
import './styles.css'
import './dashboard.css'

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
type SkillSource = { name: string; template?: string; values?: Record<string, string> } & ({ skillId: string } | { url: string })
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
  quotaHistory?: { day: string; at: string; used: number }[]
  id: string; name: string; note: string; browser: Kind; proxyId: string | null; running: boolean;
  floating?: boolean; combined?: boolean; review?: Review; embedded?: boolean; suspended?: boolean; language?: string; launchExitIp?: string
  checkedQuotaAt?: string; syncedQuotaAt?: string; syncError?: string
  group?: string; pinned?: boolean; avatar?: string; unread?: boolean
}
type Proxy = {
  id: string; name: string; scheme: string; host?: string; port?: number; authenticated: boolean;
  assignedTo: string | null; assignedCount?: number; exitIp: string | null; checkedAt: string | null;
  museCheck?: { ok: boolean; at: string }; unavailable?: boolean; exitError?: string;
  source?: string; sourceLabel?: string; latencyMs?: number
}
type ClashSource = { path: string; label: string; filter: string; exclude: string; count: number }
type Browser = { kind: Kind; path: string; available: boolean; custom: string }
type ReleaseInfo = { newer: boolean; version: string; notes: string; digest: string }
export type Snapshot = {
  notifications: EventItem[]
  hasPassword: boolean; guided: boolean; projects: Project[]; dataPath: string; interrupted: boolean
  version: string
  favorites?: SkillSource[]
  bookmarks?: { id: string; title: string; url: string; accountId: string }[]
  files?: { id: string; name: string; path: string }[]
  launcherAvailable?: boolean; compact?: boolean
  accounts: Account[]; proxies: Proxy[]; browsers: Browser[]; notice?: string;
  skills?: SkillSummary[];
  activeEmbedded: string | null; allowSharedExit?: boolean;
  ui?: { windowSize?: 'compact' | 'standard' | 'wide'; theme: ThemePref; railCollapsed: boolean; accountView?: AccountView; performanceMode?: Mode; singleAccountMode?: boolean; autoQuota?: boolean; autoUpdate?: boolean };
  clash: { source: string; core: string; filter: string; exclude: string; sources?: ClashSource[] }
}
type Tab = 'windows' | 'quota' | 'inbox' | 'projects' | 'accounts' | 'skills' | 'proxies' | 'settings'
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
  { id: 'windows', label: '窗口与性能', icon: PanelsTopLeft },
  { id: 'quota', label: '额度中心', icon: ChartColumn },
  { id: 'projects', label: '项目空间', icon: FolderOpen },
  { id: 'skills', label: 'Skill 社区', icon: Sparkles },
  { id: 'proxies', label: 'IP 与代理池', icon: Network },
  { id: 'inbox', label: '通知中心', icon: Bell },
  { id: 'settings', label: '设置', icon: Settings2 },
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

function loadCommunityRepos(keyword: string) {
  return request<CommunityRepo[]>('findCommunityRepos', { keyword })
}

function App({ onLocked }: { onLocked: () => void }) {
  async function lockDesk() {
    try {
      await request('lock')
      onLocked()
    } catch (error) { setNotice({ text: (error as Error).message, error: true }) }
  }
  const [data, setData] = useState<Snapshot | null>(null)
  const [tab, setTab] = useState<Tab>('accounts')
  const [projectId, selectProject] = useState('')
  const [setting, setSetting] = useState('通用与更新')
  const [batch, setBatch] = useState(false)
  const [selected, select] = useState<string[]>([])
  const [groupName, setGroupName] = useState('')
  const [menu, setMenu] = useState<{ id: string; x: number; y: number }>()
  const drag = useRef('')
  const [dropId, setDropId] = useState('')
  const unread = data?.notifications.filter(n => !n.read).length ?? 0
  useEffect(() => {
    setMenu(undefined)
    setBatch(false)
    select([])
    window.scrollTo(0, 0)
  }, [tab])
  const [search, setSearch] = useState('')
  const [accountFilter, setAccountFilter] = useState<AccountFilter>('all')
  const [accountSort, setAccountSort] = useState<AccountSort>('default')
  const [accountGroup, setAccountGroup] = useState('')
  const [skillSection, setSkillSection] = useState<'community' | 'local' | 'library'>('community')
  const [skillSearch, setSkillSearch] = useState('')
  const [skillTag, setSkillTag] = useState('all')
  const [quickOpen, setQuickOpen] = useState(false)
  const [quickIndex, setQuickIndex] = useState(0)
  const [history, setHistory] = useState<string[]>([])
  const [quickSearch, setQuickSearch] = useState('')
  const quickInput = useRef<HTMLInputElement>(null)
  const contextTextRef = useRef<HTMLTextAreaElement>(null)
  const collapsedBeforeQuickRef = useRef(false)
  const [proxySearch, setProxySearch] = useState('')
  const [sourceFilter, setSourceFilter] = useState('all')
  const [clashFilter, setClashFilter] = useState('')
  const [clashExclude, setClashExclude] = useState('')
  const [clashExpanded, setClashExpanded] = useState(false)
  const [groupExits, setGroupExits] = useState(true)
  const [expandedExits, setExpandedExits] = useState<string[]>([])
  const [binding, setBinding] = useState<Proxy | null>(null)
  const [parameters, setParameters] = useState<{ source: SkillSource; fields: string[]; target?: string } | null>(null)
  const [versionInfo, setVersionInfo] = useState<{ id: string; name: string; token: string; changes: string[]; canRestore: boolean; restore: boolean } | null>(null)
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
  const [notice, setNotice] = useState<{ text: string; error?: boolean; confirmExit?: () => void; confirmLabel?: string; skillCopy?: string }>()
  const [skillTarget, setSkillTarget] = useState<SkillSource | null>(null)
  const [privacy, setPrivacy] = useState(false)
  const [release, setRelease] = useState<ReleaseInfo>()
  const [updateMessage, setUpdateMessage] = useState('')
  const [updating, setUpdating] = useState(false)
  const [prepared, setPrepared] = useState(false)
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
    if ((notice?.error || notice?.text.includes('截图') || notice?.text.includes('已收藏') || notice?.text.includes('已复制文件')) && data?.activeEmbedded && railCollapsed) {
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
    guided?: boolean; compact?: boolean; performanceMode?: Mode; singleAccountMode?: boolean; autoQuota?: boolean; autoUpdate?: boolean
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
  const favorites = data?.favorites ?? []
  const bookmarks = data?.bookmarks ?? []
  const files = data?.files ?? []
  const overlayOpen = !!(menu || binding || parameters || versionInfo || skillTarget)
  function favoriteButton(source: SkillSource) {
    const saved = favorites.some(f => 'skillId' in f ? 'skillId' in source && source.skillId === f.skillId : 'url' in source && source.url === f.url)
    return <button className="button sm" type="button" aria-pressed={saved} disabled={!!busy}
      onClick={() => void act('library', { action: 'favorite', source }, '')}>
      <Star size={14} fill={saved ? 'currentColor' : 'none'} />{saved ? '已收藏' : '收藏'}</button>
  }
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
        if (command === 'importClash' || command === 'syncClash') {
          setClashExpanded(false)
          setProxyFilter('all')
          setProxySearch('')
          setSourceFilter('all')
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

  const pauseUntil = useRef(0)
  async function cancelQuotaRefresh() {
    pauseUntil.current = Date.now() + 3600000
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
  const [, setMinute] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => { if (!document.hidden) setMinute(v => v + 1) }, 60000)
    return () => clearInterval(timer)
  }, [])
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
  const proxyById = new Map(proxies.map(p => [p.id, p]))
  const accountEffectiveIp = new Map<string, string>()
  const accountIpCounts = new Map<string, number>()
  for (const account of accounts) {
    const proxy = account.proxyId ? proxyById.get(account.proxyId) : undefined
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
    const proxy = account.proxyId ? proxyById.get(account.proxyId) : undefined
    const effectiveIp = accountEffectiveIp.get(account.id) ?? null
    const ipConflict = !!effectiveIp && (accountIpCounts.get(effectiveIp) ?? 0) > 1
    const drifted = !!(account.launchExitIp && proxy?.exitIp && !proxy.exitError && !proxy.unavailable
      && account.launchExitIp !== proxy.exitIp)
    const isActive = !!(account.embedded || account.running)
    const lowQuota = account.syncedQuotaAt && now - Date.parse(account.syncedQuotaAt) < 3600000 && (account.review?.quotaUsed ?? 0) >= 90
    const needsAttention = !!lowQuota || !!account.syncError || drifted || !!proxy?.exitError || proxy?.museCheck?.ok === false || account.review?.sessionState === 'needsLogin' || reviewDue(account.review, now)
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
  const ready = (p: Proxy) => healthy(p) && p.museCheck?.ok !== false
  const unusedExit = (p: Proxy) => ready(p) && !p.assignedTo && !accountIpCounts.has(p.exitIp!) &&
    !exitGroups.get(p.exitIp!)?.some(other => other.assignedTo)
  const assignable = (p: Proxy) => ready(p) && (allowSharedExit || unusedExit(p))
  const pendingProxy = (p: Proxy) => !p.exitIp && !failed(p)
  const exitTotal = (items: Proxy[]) => new Set(items.map(p => p.exitIp)).size
  const proxyFilterCounts = {
    available: sourceScopedProxies.filter(assignable).length,
    bound: sourceScopedProxies.filter(p => p.assignedTo).length,
    pending: sourceScopedProxies.filter(pendingProxy).length,
    healthy: sourceScopedProxies.filter(healthy).length,
    unbound: sourceScopedProxies.filter(proxy => !proxy.assignedTo).length,
    all: sourceScopedProxies.length,
    duplicate: sourceScopedProxies.filter(proxy => !!proxy.exitIp && (exitCounts.get(proxy.exitIp) ?? 0) > 1).length,
    failed: sourceScopedProxies.filter(failed).length,
  }
  const filteredProxies = sourceScopedProxies.filter(proxy => {
    if (proxyFilter === 'healthy' && !healthy(proxy)) return false
    if (proxyFilter === 'unbound' && proxy.assignedTo) return false
    if (proxyFilter === 'available' && !assignable(proxy)) return false
    if (proxyFilter === 'bound' && !proxy.assignedTo) return false
    if (proxyFilter === 'pending' && !pendingProxy(proxy)) return false
    if (![proxy.name, proxy.exitIp, proxy.assignedTo, proxy.sourceLabel].join(' ').toLowerCase().includes(proxySearch.trim().toLowerCase())) return false
    if (proxyFilter === 'failed') return failed(proxy)
    if (proxyFilter === 'duplicate') return !!proxy.exitIp && (exitCounts.get(proxy.exitIp) ?? 0) > 1
    return true
  }).sort((a, b) => Number(healthy(b)) - Number(healthy(a)) || Number(failed(a)) - Number(failed(b))
    || (a.latencyMs ?? Number.MAX_SAFE_INTEGER) - (b.latencyMs ?? Number.MAX_SAFE_INTEGER))
  const bestProxy = filteredProxies.find(p => unusedExit(p) && p.latencyMs != null) ??
    filteredProxies.find(p => assignable(p) && p.latencyMs != null)
  const grouped = new Map<string, Proxy[]>()
  for (const p of filteredProxies) {
    const key = groupExits && healthy(p) ? p.exitIp! : p.id
    if (!grouped.has(key)) grouped.set(key, [])
    grouped.get(key)!.push(p)
  }
  const shownProxies = [...grouped.entries()].flatMap(([key, group]) => {
    if (group.length === 1) return group
    const lead = group.find(p => p.assignedTo) || group.find(ready) || group[0]
    return expandedExits.includes(key) ? [lead, ...group.filter(p => p !== lead)] : [lead]
  })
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
  const attention = accounts.filter(a => accountMeta.get(a.id)?.needsAttention)
  const failures = accounts.filter(a => a.syncError)
  const recentQuotas = accounts.filter(a => !a.syncError && a.syncedQuotaAt &&
    now - Date.parse(a.syncedQuotaAt) < 3600000)
  const recommended = recentQuotas.filter(a => !accountMeta.get(a.id)?.needsAttention &&
    a.review?.sessionState === 'signedIn' && (a.review.quotaUsed ?? 100) < 100 &&
    (!a.proxyId || proxyById.has(a.proxyId)))
    .sort((a, b) => a.review!.quotaUsed! - b.review!.quotaUsed!)[0]
  const freshIds = new Set(recentQuotas.map(a => a.id))
  function syncLabel(a: Account) {
    const meta = accountMeta.get(a.id)!
    const problem = a.syncError?.startsWith('出口 IP 已从') ? '出口变化，请确认线路' : a.syncError
    const network = meta.proxy?.exitError ? '出口检测失败' : meta.proxy?.museCheck?.ok === false ? 'Muse 不可达' : ''
    return <div className="sync-label">
      {network && <strong>{network}</strong>}
      {problem && <div className="sync-warning">
        <span>{problem}</span>
        <button type="button" className="button sm" disabled={!!busy}
          aria-label={'重新检测 ' + a.name} onClick={() => void act('refreshQuota', { id: a.id }, '')}>重新检测</button>
      </div>}
      {a.checkedQuotaAt && problem && <small>最近检查 {formatDate(a.checkedQuotaAt)}</small>}
      {a.syncedQuotaAt && <small>上次同步 {formatDate(a.syncedQuotaAt)}</small>}
    </div>
  }
  function quotaDisplay(a: Account) {
    const used = a.review?.quotaUsed
    const extra = getExtraQuota(a.review)
    if (!a.syncedQuotaAt || used == null) return <div className="quota-empty">
      <span>周额度 · 暂未获取</span><span>额外额度 · 暂未获取</span>
    </div>
    if (!freshIds.has(a.id)) return <div className="quota-history">
      <span>上次周额度剩余 {100 - used}%</span>
      {extra && <span>上次额外额度 · {extra.remaining || (extra.used != null ? '已用 ' + extra.used + '%' : extra.raw)}</span>}
      <small>历史记录，数据可能已过期</small>
    </div>
    return <>
      <QuotaBar value={used} compact />
      {a.review?.quotaReset && <small className="quota-reset-line">周额度重置：{formatDate(a.review.quotaReset)}</small>}
      {extra?.used != null
        ? <QuotaBar value={extra.used} compact variant="extra"
            label={extra.neverExpires ? '额外额度 · 从不过期' : '额外额度'}
            detail={extra.remaining ?? undefined} />
        : <div className="quota-extra-inline"><span>额外额度</span>
            <small>{extra?.remaining || extra?.raw || '暂未获取'}</small></div>}
    </>
  }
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
    const order = (a: Account) => freshIds.has(a.id) ? a.review?.quotaUsed ?? 999 : 999
    shownAccounts.sort((a, b) => order(a) - order(b))
  }
  if (accountSort !== 'default') {
    shownAccounts.sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned))
  }

  const title = tabs.find(item => item.id === tab)?.label
  const descriptions = {
    windows: '勾选多个账号后，默认在同一个窗口内分屏。',
    quota: '比较各账号的周额度、重置时间和最近 30 天的同步记录。',
    inbox: '保留最近 100 条额度变化与同步提醒。',
    projects: '把相关账号、对话、Skill 和常用文件放在一起。一个账号可以参与多个项目。',
    accounts: '查看运行状态、剩余额度与需要处理的账号。',
    skills: skillSection === 'community' ? '浏览公开 Skill，按用途查找并查看 GitHub 原文。' : '管理已保存的 Skill，切换账号时可以复制内容或定位文件。',
    proxies: '为账号绑定固定的代理配置，按需查看该代理的实际出口 IP。',
    settings: '管理软件更新、额度同步、浏览器和工作区备份。',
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

  async function checkSkill(id: string, name: string, restore = false) {
    setBusy('updateSkill')
    try {
      const result = await request<{ token: string; changes: string[]; canRestore: boolean }>('updateSkill', { id, restore })
      setVersionInfo({ ...result, id, name, restore })
    } catch (error) { setNotice({ text: (error as Error).message, error: true }) }
    finally { setBusy('') }
  }

  async function useSkill(source: SkillSource, target?: string) {
    setBusy('skillTemplate')
    try {
      const { fields, template } = await request<{ fields: string[]; template: string }>('skillTemplate', source)
      source = { ...source, template }
      if (fields.length) {
        if (activeAccount) await act('leaveEmbedded', {}, '')
        setParameters({ source, fields, target })
        return
      }
      if (target) openWithSkill(source, target)
      else chooseSkillAccount(source)
    } catch (error) { setNotice({ text: (error as Error).message, error: true }) }
    finally { setBusy(current => current === 'skillTemplate' ? '' : current) }
  }
  function chooseSkillAccount(source: SkillSource) {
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
  useEffect(() => {
    const id = data?.activeEmbedded
    if (id) setHistory(old => [id, ...old.filter(value => value !== id)].slice(0, 10))
  }, [data?.activeEmbedded])
  const previous = history.map(id => accounts.find(a => a.id === id)).find(a => a && a.id !== activeAccount?.id)
  const canSleepOthers = accounts.some(account => account.id !== activeAccount?.id && account.embedded && !account.suspended)
  const hasOtherEmbedded = accounts.some(account => account.id !== activeAccount?.id && account.embedded)

  function openQuickPicker() {
    setQuickIndex(0)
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

  async function checkVersion(silent = false) {
    setUpdating(true)
    try {
      const info = await request<ReleaseInfo>('checkUpdate')
      setRelease(info)
      setUpdateMessage(info.newer ? '发现新版本 v' + info.version : '暂无更新 · GitHub 最新发布 v' + info.version)
    } catch (e) {
      if (!silent) setUpdateMessage((e as Error).message)
    } finally { setUpdating(false) }
  }
  async function installVersion(version: string) {
    setUpdating(true)
    setUpdateMessage('正在下载并校验，请保持工作台运行…')
    try {
      setUpdateMessage(await request<string>('installUpdate', { version }))
      setPrepared(true)
    } catch (e) { setUpdateMessage((e as Error).message) }
    finally { setUpdating(false) }
  }
  useEffect(() => {
    if (!data?.ui?.autoUpdate || prepared) return
    const timer = window.setTimeout(() => void checkVersion(true), 3500)
    const daily = window.setInterval(() => void checkVersion(true), 86400000)
    return () => { clearTimeout(timer); clearInterval(daily) }
  }, [data?.ui?.autoUpdate, prepared])

  useEffect(() => {
    if (!data?.ui?.autoQuota || data.interrupted || activeAccount || busy || editor || overlayOpen || quickOpen || privacy || tab !== 'accounts') return
    const tick = () => {
      if (Date.now() >= pauseUntil.current && !document.hidden && data.accounts.some(a => !a.embedded &&
        (!a.checkedQuotaAt || Date.now() - Date.parse(a.checkedQuotaAt) >= 3600000))) {
        void act('refreshAllQuotas', { mode: 'auto' }, '')
      }
    }
    const timer = window.setTimeout(tick, 30000)
    const hourly = window.setInterval(tick, 60000)
    return () => { clearTimeout(timer); clearInterval(hourly) }
  }, [data, busy, editor, overlayOpen, quickOpen, privacy, tab, activeAccount])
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

  const chosen = shownAccounts.filter(a => selected.includes(a.id)).map(a => a.id)
  const menuAccount = accounts.find(a => a.id === menu?.id)
  const manual = accountSort === 'default' && !busy && !batch
  const run = (command: string, payload: object) => void act(command, payload, '')
  function moveAccount(id: string, target: string) {
    if (manual && id && target && id !== target) run('editAccounts', { action: 'move', ids: [id], target })
  }
  function itemProps(a: Account) {
    return {
      'data-selected': batch && selected.includes(a.id),
      'data-target': dropId === a.id,
      onContextMenu: (e: React.MouseEvent) => {
        e.preventDefault()
        if (!busy) setMenu({ id: a.id, x: e.clientX, y: e.clientY })
      },
      onDragOver: (e: React.DragEvent) => {
        if (manual && drag.current) { e.preventDefault(); setDropId(a.id) }
      },
      onDrop: (e: React.DragEvent) => {
        if (drag.current) { e.preventDefault(); moveAccount(drag.current, a.id); drag.current = ''; setDropId('') }
      },
    }
  }
  function handle(a: Account) {
    if (batch) return <input type="checkbox" aria-label={'选择 ' + a.name} checked={selected.includes(a.id)}
      onChange={e => select(e.target.checked ? [...selected, a.id] : selected.filter(id => id !== a.id))} />
    if (!manual) return null
    return <span draggable title="拖动排序，置顶与普通账号分别排序" className="sort-grip"
      onDragStart={e => { drag.current = a.id; e.dataTransfer.setData('text/plain', a.id); e.dataTransfer.effectAllowed = 'move' }}
      onDragEnd={() => { drag.current = ''; setDropId('') }}><GripVertical size={16} /></span>
  }
  function more(a: Account) {
    return <button className="icon-button outlined sm" disabled={!!busy} title="更多操作 · 也可右键账号" aria-label={'更多操作 ' + a.name}
      onClick={e => { const rect = e.currentTarget.getBoundingClientRect(); setMenu({ id: a.id, x: rect.left, y: rect.bottom }) }}>
      <Ellipsis size={16} /></button>
  }
  function avatar(a: Account, small = false) {
    const tip = (a.pinned ? '取消置顶 ' : '置顶 ') + a.name
    return <button type="button" className={'avatar muse-avatar avatar-pin' + (small ? ' sm' : '')}
      onClick={() => void act('pinAccount', { id: a.id, pinned: !a.pinned }, '')}
      title={tip} aria-label={tip} aria-pressed={!!a.pinned} disabled={!!busy}>
      {a.avatar ? <span>{a.avatar}</span> : <MuseIcon size={small ? 18 : 22} />}
      <Pin size={12} className="pin-mark" />
    </button>
  }
  async function goTo(page: Tab, refresh = false) {
    closeQuickPicker()
    if (activeAccount) await act('leaveEmbedded', {}, '')
    setTab(page)
    if (refresh) await act('refreshAllQuotas', {}, '')
  }
  function takeScreenshot() {
    if (!activeAccount) return
    closeQuickPicker()
    void act('screenshot', { id: activeAccount.id }, '')
  }
  function goBack() {
    if (previous) switchAccount(previous)
    else setNotice({ text: '本次启动还没有其他使用过的账号。', error: true })
  }
  useEffect(() => {
    function shortcut(event: Event) {
      if (!data || privacy || busy || overlayOpen || editor) return
      const key = (event as CustomEvent<string>).detail
        if (key === 'status') void request<Snapshot>('snapshot').then(commitSnapshot, () => {})
      else if (key === 'previous') goBack()
      else if (key === 'home' || key === 'refresh') void goTo('accounts', key === 'refresh')
      else if (key === 'k') openQuickPicker()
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
      if (!data || privacy || busy || overlayOpen || editor || !event.ctrlKey || event.altKey || event.shiftKey || event.metaKey) return
      const key = event.key.toLowerCase()
      if (event.code === 'Backquote') {
        event.preventDefault()
        goBack()
      } else if (key === 'k') {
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

  const commands = quickOpen ? [
    ...accounts.map(a => ({ name: a.name, hint: a.unread ? '回复已结束' : a.group || '账号',
      terms: [a.group, a.note, names[a.browser], accountMeta.get(a.id)?.effectiveIp, accountMeta.get(a.id)?.proxy?.name, '账号'].join(' '), run: () => switchAccount(a) })),
    ...(previous ? [{ name: '返回上一个账号', hint: previous.name, terms: '切换', run: goBack }] : []),
    ...(activeAccount ? [{ name: '截图提问', hint: '框选区域', terms: '截图', run: takeScreenshot }] : []),
    ...(data?.projects || []).map(p => ({ name: p.name, hint: '项目', terms: p.notes, run: () => {
      selectProject(p.id); void goTo('projects')
    } })),
    ...(quickSearch.trim() ? proxies : []).map(p => ({ name: p.name, hint: '代理', terms: [p.exitIp, p.host, p.sourceLabel].join(' '), run: () => {
      setSourceFilter('all'); setProxyFilter('all'); setProxySearch(p.name); void goTo('proxies')
    } })),
    ...tabs.map(t => ({ name: t.label, hint: '前往', terms: t.id, run: () => void goTo(t.id) })),
    { name: '更新全部额度', hint: '操作', terms: '刷新', run: () => void goTo('accounts', true) },
    { name: '检查软件更新', hint: '操作', terms: '版本', run: () => { setSetting('通用与更新'); void goTo('settings'); void checkVersion() } },
    { name: dark ? '切换浅色模式' : '切换深色模式', hint: '外观', terms: '主题', run: () => {
      closeQuickPicker(); void updateUi({ theme: dark ? 'light' : 'dark' })
    } },
    { name: data?.compact ? '恢复标准布局' : '切换紧凑布局', hint: '外观', terms: '密度', run: () => {
      closeQuickPicker(); void updateUi({ compact: !data?.compact })
    } },
    ...favorites.filter(f => 'url' in f).map(f => ({ name: f.name, hint: '收藏', terms: 'skill', run: () => {
      closeQuickPicker(); void useSkill(f, activeAccount?.id)
    } })),
    ...files.map(file => ({ name: file.name, hint: '复制文件', terms: '常用文件', run: () => {
      closeQuickPicker(); void act('library', { action: 'copyFile', id: file.id }, '')
    } })),
    ...bookmarks.map(item => ({ name: item.title, hint: '收藏对话', terms: '对话', run: () => {
      closeQuickPicker(); run('openBookmark', { id: item.id })
    } })),
    ...skills.map(skill => ({ name: skill.name, hint: 'Skill', terms: ['skill', ...skill.tags].join(' '), run: () => {
      closeQuickPicker()
      const source = { name: skill.name, skillId: skill.id }
      void useSkill(source, activeAccount?.id)
    } })),
  ].filter(item => quickSearch.trim().toLowerCase().split(/\s+/).every(term =>
    [item.name, item.terms, item.hint].join(' ').toLowerCase().includes(term)))
    .sort((a, b) => Number(b.name.toLowerCase().startsWith(quickSearch.trim().toLowerCase())) -
      Number(a.name.toLowerCase().startsWith(quickSearch.trim().toLowerCase()))) : []
  const quickPicker = quickOpen && <>
    <label className="field"><input aria-label="搜索命令" ref={quickInput} value={quickSearch} placeholder="搜索账号、项目、代理、Skill 或操作"
      onChange={event => { setQuickIndex(0); setQuickSearch(event.target.value) }}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return
        if (event.key === 'Enter') { event.preventDefault(); commands[quickIndex]?.run() }
        if (event.key === 'Escape') { event.preventDefault(); closeQuickPicker() }
        if (commands.length && ['ArrowUp', 'ArrowDown'].includes(event.key)) {
          event.preventDefault()
          const next = (quickIndex + (event.key === 'ArrowDown' ? 1 : -1) + commands.length) % commands.length
          setQuickIndex(next)
          document.getElementById('cmd-' + next)?.scrollIntoView({ block: 'nearest' })
        }
      }} /></label>
    <nav className="quick-account-results" aria-label="搜索结果">
      {commands.map((item, i) => <button type="button" id={'cmd-' + i} className={'nav' + (quickIndex === i ? ' active' : '')}
        key={i} onClick={item.run}><span className="rail-name">{item.name}</span><small>{item.hint}</small></button>)}
      {!commands.length && <p className="hint">没有匹配项</p>}
    </nav>
  </>
  const openingAccount = busy === 'openEmbedded' || busy === 'openAccount' || busy === 'useSkillInMuse'
  const noticeView = !activeAccount && openingAccount ? <div className="notice" role="status"><LoaderCircle size={15} className="spin" /> 正在打开 Muse…</div>
    : notice && <div className={notice.error ? 'notice error' : 'notice'}
    role={notice.error ? 'alert' : 'status'}>
    <div>{notice.text}
      {notice.confirmExit && <button type="button" className="button" disabled={!!busy}
        onClick={notice.confirmExit}>{notice.confirmLabel}</button>}
      {notice.skillCopy && <button type="button" className="button sm"
        onClick={() => copyText('muse-skill-copy', notice.skillCopy!)}>{copiedKey === 'muse-skill-copy' ? '已复制' : '复制内容'}</button>}
    </div>
    <button type="button" className="icon-button" aria-label="关闭提示" onClick={() => setNotice(undefined)}><X size={16} /></button>
  </div>

  if (privacy) return <main className={'private-view' + (dark ? ' dark' : '')}>
    <header className="heading"><h1>Muse Desk · 隐私概览</h1>
      <button className="button" onClick={() => setPrivacy(false)}>退出隐私模式</button></header>
    <p>仅显示匿名账号与周额度。退出后恢复正常显示。</p>
    {accounts.map((a, i) => <section className="surface private-row" key={a.id}>
      <b>账号 {String(i + 1).padStart(2, '0')}</b>
      <span>{a.syncError ? '待检查' : a.embedded || a.running ? '运行中' : '已关闭'}</span>
      {freshIds.has(a.id) && a.review?.quotaUsed != null ? <QuotaBar value={a.review.quotaUsed} compact /> : '待同步'}
    </section>)}
  </main>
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
              <span>{account.avatar ? account.avatar + ' ' : ''}{account.name}</span>
              {account.unread && <Bell size={13} aria-label="回复已结束" />}
            </button>
          })}
        </nav>
        <div className="embedded-tab-actions">
          <span className="embedded-route" title={proxy?.name || '直连'}><Network size={13} /><span>{proxy?.name || '直连'}</span></span>
          {previous && <button type="button" className="embedded-tool" title={'上一个账号 · ' + previous.name}
            aria-label="上一个账号" disabled={!!busy} onClick={goBack}><History size={15} /></button>}
          {data?.hasPassword && <button className="embedded-tool" disabled={!!busy} title="锁定工作台" onClick={lockDesk}><LockKeyhole size={15} /></button>}
          <button className="embedded-tool" disabled={!!busy} title="分离到独立窗口" aria-label="分离到独立窗口"
            onClick={() => void act('detach', { id: activeAccount.id }, '')}><PanelsTopLeft size={16} /></button>
          <button type="button" className="embedded-tool" aria-label="截图提问" title="框选截图放入对话，Esc 取消"
            disabled={!!busy} onClick={takeScreenshot}><Camera size={15} /></button>
          <button className="embedded-tool" type="button" aria-label="命令面板" title="命令面板 (Ctrl+K)" disabled={!!busy}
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
            onClick={() => void prepareContext()}><FileText size={14} />任务接续 / 导出</button>
          <button type="button" className="button sm" disabled={!!busy}
            onClick={() => void act('library', { action: 'bookmark' }, '已收藏当前对话。')}><Bookmark size={14} />收藏对话</button>
          <button type="button" className="button sm" disabled={!!busy}
            onClick={() => { void goTo('skills'); setSkillSection('library') }}>常用文件</button>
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
    <div className={'shell' + (dark ? ' dark' : '') + (data?.compact ? ' dense' : '')}>
      <aside className="sidebar">
        <div className="brand"><MuseDeskMark size={36} /><span>Muse Desk</span></div>
        <button className="launch-search" disabled={!!busy} onClick={openQuickPicker}><Search size={15} />全局搜索<kbd>Ctrl K</kbd></button>
        <nav aria-label="工作区">
          {tabs.map(({ id, label, icon: Icon }) => {
            const badge = id === 'inbox' && unread ? { text: unread, tone: 'warn' }
              : id === 'settings' && release?.newer && !prepared ? { text: '新', tone: 'online' }
              : id === 'accounts' && attention.length > 0 ? { text: attention.length, tone: 'danger' }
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
          <button className="nav" disabled={!!busy || !!editor || quickOpen} onClick={() => setPrivacy(true)}>
            <ShieldAlert size={17} />隐私概览</button>
          {data?.hasPassword && <button className="nav" disabled={!!busy} onClick={lockDesk}>
            <LockKeyhole size={17} />锁定工作台</button>}
          <button className="nav" disabled={!data || !!busy} onClick={() => void act('hideToTray', {}, '')}>
            <Monitor size={17} />收起到托盘
          </button>
        </div>
      </aside>

      <main className="workspace">
        <header className="heading">
          <div><h1>{title}</h1><p>{descriptions[tab]}</p></div>
          {(tab === 'accounts' || tab === 'quota') && <div className="heading-actions">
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

        {data?.interrupted && <section className="surface desk-card welcome">
          <h2>上次运行未正常结束</h2>
          <small>已重新读取本地工作区，自动额度同步暂时暂停。请核对账号和项目。若数据不完整，可到设置恢复备份。</small>
          <div className="desk-actions">
            <button className="button primary" disabled={!!busy} onClick={() => void act('resumeSession', {}, '已恢复正常运行。')}>继续使用</button>
            <button className="button" onClick={() => { setSetting('数据与安全'); setTab('settings') }}>查看诊断与备份</button>
          </div>
        </section>}
        {data && tab === 'windows' && <Windows data={data} busy={!!busy} run={run} change={performanceMode => void updateUi({ performanceMode })} />}
        {data && tab === 'quota' && <QuotaCenter accounts={accounts} fresh={freshIds} run={run} now={now} busy={!!busy} />}
        {data && tab === 'inbox' && <Inbox data={data} run={run} busy={!!busy} />}
        {data && tab === 'projects' && <Projects selected={projectId} select={selectProject} data={data} busy={!!busy} commit={commitSnapshot}
          run={(command, payload) => void act(command, payload, '')}
          use={skill => void useSkill({ name: skill.name, skillId: skill.id })} />}
        {data && tab === 'accounts' && !data.guided && <section className="surface desk-card welcome">
          <div className="desk-line"><h2>开始使用 Muse Desk</h2>
            <button className="button sm" onClick={() => void updateUi({ guided: true })}>收起引导</button></div>
          <div className="desk-actions">
            <button className="button" disabled={!!busy} onClick={() => edit({ type: 'account' })}>1　添加账号</button>
            <button className="button" disabled={!!busy || !accounts.length} onClick={() => switchAccount(accounts[0])}>2　打开 Muse 并登录</button>
            <button className="button" onClick={() => setTab('projects')}>3　创建项目</button>
          </div>
          <small>账号名仅作本地标识。需要独立线路时先到「IP 与代理池」添加代理。登录后可用顶部的分离按钮同时查看多个账号。</small>
        </section>}
        {!data && <div className="surface loading" role="status">{notice?.error ? <>
          工作区加载失败。若配置损坏，可选择加密备份恢复，损坏的原文件会保存在 backups 目录。
          <button className="button" disabled={!!busy} onClick={() => void act('recoverSettings', { lastClean: true }, '已恢复上次正常退出时的配置。')}>恢复上次正常配置</button>
          <button className="button" disabled={!!busy} onClick={() => void act('recoverSettings', {}, '已恢复工作区。')}>选择备份恢复</button>
          <button className="button" onClick={() => void act('openDataDir', {}, '')}>打开数据目录</button>
        </> : '正在连接本地工作区…'}</div>}
        {data && tab === 'accounts' && (() => {
          const recordedValues = recentQuotas.map(account => account.review?.quotaUsed).filter((value): value is number => value != null)
          const avgUsed = recordedValues.length > 0
            ? Math.round(recordedValues.reduce((sum, v) => sum + v, 0) / recordedValues.length)
            : null
          const avgRemaining = avgUsed != null ? Math.max(0, 100 - avgUsed) : null
          const extraEntries = recentQuotas.map(a => getExtraQuota(a.review)).filter((item): item is ExtraQuotaInfo => item !== null)
          const extraUsedValues = extraEntries.map(item => item.used).filter((value): value is number => value != null)
          const avgExtraRemaining = extraUsedValues.length > 0
            ? Math.round(100 - extraUsedValues.reduce((sum, v) => sum + v, 0) / extraUsedValues.length)
            : null
          const signedInCount = recentQuotas.filter(a => a.review?.sessionState === 'signedIn').length
          const needsLoginCount = accounts.filter(a => a.review?.sessionState === 'needsLogin').length
          const upcomingReset = recentQuotas
            .filter(account => !!account.review?.quotaReset && Date.parse(account.review.quotaReset) > now)
            .sort((a, b) => Date.parse(a.review!.quotaReset!) - Date.parse(b.review!.quotaReset!))[0]
          return <>
          {recommended && <div className="notice recommendation">
            <span>推荐 · {recommended.name}　周额度剩余 {100 - recommended.review!.quotaUsed!}%</span>
            <button className="button" disabled={!!busy} onClick={() => switchAccount(recommended)}>立即使用</button>
          </div>}
          {attention.length > 0 && <div className="notice reminder">
            <span><Bell size={16} />{attention.length} 个账号需要关注</span>
            {!!failures.length && <button className="button" disabled={!!busy}
              onClick={() => void act('refreshAllQuotas', { mode: 'failed' }, '')}>重试失败项 ({failures.length})</button>}
            <button type="button" className="button" onClick={() => setAccountFilter('attention')}>查看需关注</button>
          </div>}
          {accounts.length > 0 && <div className="metrics" aria-label="账号概览">
            <button onClick={() => { setAccountFilter('all'); setAccountGroup(''); setSearch('') }}><span>全部账号</span><b>{accounts.length}</b><small>{signedInCount} 个近期确认登录</small></button>
            <button onClick={() => setAccountFilter('active')}><span>运行中</span><b>{activeCount}</b><small>{accounts.length - activeCount} 个已关闭</small></button>
            <button onClick={() => setTab('quota')} title={upcomingReset ? '即将重置 · ' + upcomingReset.name : '查看额度趋势'}><span>周额度平均剩余</span>
              <b>{avgRemaining == null ? '—' : avgRemaining + '%'}</b><small>近一小时同步 {recordedValues.length}/{accounts.length}</small></button>
            <button onClick={() => setAccountFilter('attention')}><span>需要关注</span><b className={attention.length ? 'metric-warning' : ''}>{attention.length}</b>
              <small>{needsLoginCount} 个需登录</small></button>
          </div>}
          {!!extraEntries.length && <p className="extra-summary">额外额度 · {extraEntries.length} 个账号有记录{avgExtraRemaining != null && '，平均剩余 ' + avgExtraRemaining + '%'}</p>}
          <div className="toolbar account-toolbar">
            <button className={'button' + (batch ? ' primary' : '')} disabled={!accounts.length || !!busy} onClick={() => {
              setBatch(!batch); select([]); setGroupName('')
            }}>{batch ? '退出批量' : '批量管理'}</button>
            <div className="toolbar-controls">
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
          {batch && <fieldset className="surface batch-strip" disabled={!!busy}>
            <label><input type="checkbox" checked={!!shownAccounts.length && chosen.length === shownAccounts.length}
              onChange={e => select(e.target.checked ? shownAccounts.map(a => a.id) : [])} /> 当前筛选 · 已选 {chosen.length}</label>
            <button className="button sm" disabled={!chosen.length} onClick={() => run('editAccounts', { action: 'pin', ids: chosen })}>置顶</button>
            <button className="button sm" disabled={!chosen.length} onClick={() => run('editAccounts', { action: 'unpin', ids: chosen })}>取消置顶</button>
            <button className="button sm" disabled={!chosen.length} onClick={() => run('refreshAllQuotas', { ids: chosen })}>同步所选</button>
            <input aria-label="批量分组名称" maxLength={24} placeholder="分组名称" value={groupName} onChange={e => setGroupName(e.target.value)} />
            <button className="button sm" disabled={!chosen.length || !groupName.trim()} onClick={() => run('editAccounts', { action: 'group', ids: chosen, group: groupName })}>设为分组</button>
            <button className="button sm" disabled={!chosen.length} onClick={() => run('editAccounts', { action: 'group', ids: chosen, group: '' })}>移出分组</button>
          </fieldset>}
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
                  return <article className="account-row" key={account.id} {...itemProps(account)}>
                    <div className="account-row-main">
                      {handle(account)}{avatar(account, true)}
                      <div className="identity">
                        <h2 title={account.name}>{account.name}{account.floating && (account.combined ? ' · 组合窗口' : ' · 独立窗口')}{account.unread && <Bell size={13} aria-label="回复已结束" />}</h2>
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
                        {meta.ipConflict && !allowSharedExit && <span className="pill warn"
                          title={allowSharedExit ? '与另一个账号共用相同的出口 IP' : '与另一个账号使用了相同的出口 IP'}>
                          <ShieldAlert size={11} />同出口
                        </span>}
                      </div>
                      <div className="account-net-sub">
                        <span className="account-proxy-label" title={meta.proxy?.name}>{meta.proxy?.name || '直连'}</span>
                        {meta.effectiveIp && <button type="button" className="copy-inline mono" title="点击复制出口 IP"
                          onClick={() => copyText('acc-list-' + account.id, meta.effectiveIp!)}>
                          {meta.drifted && '原出口 '}
                          <span>{meta.effectiveIp}</span>
                          {copiedKey === 'acc-list-' + account.id ? <Check size={11} /> : <Copy size={11} />}
                        </button>}
                        {meta.drifted && <small className="check-failed">出口已变化 · 最新 {meta.proxy?.exitIp}</small>}
                      </div>
                    </div>
                    <div className="account-row-quota">
                        {quotaDisplay(account)}
                        {syncLabel(account)}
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
                        {more(account)}
                      </div>
                  </article>
                })}
              </div>
              : <div className="cards">{shownAccounts.map(account => {
                const meta = accountMeta.get(account.id)!
                const isOpening = openingId === account.id

                return (
                  <article className="card surface" key={account.id} {...itemProps(account)}>
                    <div className="card-top">
                      <div className="drag-avatar">{handle(account)}{avatar(account)}</div>
                      <div className="identity">
                        <h2 title={account.name}>{account.name}{account.floating && (account.combined ? ' · 组合窗口' : ' · 独立窗口')}{account.unread && <Bell size={13} aria-label="回复已结束" />}</h2>
                        <span>
                          <Monitor size={12} />{names[account.browser]}
                          {account.language && <span className="pill muted">{account.language}</span>}
                        </span>
                      </div>
                      {more(account)}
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
                      {meta.ipConflict && !allowSharedExit && <span className="pill warn"
                        title={allowSharedExit ? '与另一个账号共用相同的出口 IP' : '与另一个账号使用了相同的出口 IP'}>
                        <ShieldAlert size={12} />同出口 IP
                      </span>}
                    </div>
                    {account.note && <p className="note">{account.note}</p>}
                    <dl>
                      <div><dt>网络</dt><dd title={meta.proxy?.name}>{meta.proxy ? meta.proxy.name : '直连（忽略系统代理）'}</dd></div>
                      {meta.effectiveIp && <div>
                        <dt>{meta.drifted ? '原出口' : '出口 IP'}</dt>
                        <dd>
                          <button type="button" className="copy-inline mono" title="点击复制出口 IP"
                            onClick={() => copyText('acc-' + account.id, meta.effectiveIp!)}>
                            <span>{meta.effectiveIp}</span>
                            {copiedKey === 'acc-' + account.id ? <Check size={12} /> : <Copy size={12} />}
                          </button>
                          {meta.drifted && <small className="check-failed ip-drift">出口已变化 · 最新 {meta.proxy?.exitIp}</small>}
                        </dd>
                      </div>}
                      {account.review?.reviewAt && <div>
                        <dt>复查提醒</dt>
                        <dd className={reviewDue(account.review, now) ? 'check-failed' : ''}>{remaining(account.review.reviewAt, now)}</dd>
                      </div>}
                    </dl>
                    <div className="card-quotas">{quotaDisplay(account)}</div>
                    {syncLabel(account)}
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
          <button type="button" className={skillSection === 'library' ? 'button active' : 'button'}
            onClick={() => setSkillSection('library')}><Star size={16} />我的收藏 · 常用文件</button>
        </nav>}
        {data && tab === 'skills' && skillSection === 'library' && <div className="library-grid">
          <section className="surface"><h2>收藏的 Skill · {favorites.length}</h2>
            {!favorites.length && <p className="hint">在社区或我的仓库点击星标，即可在这里快速使用。</p>}
            {favorites.map(f => {
              const local = 'skillId' in f ? skills.find(s => s.id === f.skillId) : null
              return <div className="library-row" key={'skillId' in f ? f.skillId : f.url}>
                <strong>{local?.name || f.name}</strong>{favoriteButton(f)}
                <button className="button sm" disabled={!!busy} onClick={() => void useSkill(f)}>在 Muse 中使用</button>
              </div>
            })}
          </section>
          <section className="surface"><h2>收藏的对话 · {bookmarks.length}</h2>
            <p className="hint">从账号顶部的更多工具收藏。打开时会在原账号中跳转，请先保存当前草稿。</p>
            {bookmarks.map(item => <div className="library-row" key={item.id}>
              <strong title={item.url}>{item.title}<small>{accounts.find(a => a.id === item.accountId)?.name}</small></strong>
              <button className="button sm" disabled={!!busy} onClick={() => void act('openBookmark', { id: item.id }, '')}>打开</button>
              <button className="button sm" disabled={!!busy} onClick={() => void act('library', { action: 'bookmarks', id: item.id }, '')}>取消收藏</button>
            </div>)}
          </section>
          <section className="surface"><h2>常用文件 · {files.length}</h2>
            <p className="hint">只保存路径。可在对话中按 Ctrl+K 搜索并复制文件，按 Ctrl+V 粘贴。移除不删除原文件。</p>
            <button className="button sm" disabled={!!busy} onClick={() => void act('library', { action: 'files' }, '')}>添加常用文件</button>
            {files.map(file => <div className="library-row" key={file.id}>
              <strong title={file.path}>{file.name}<small>{file.path}</small></strong>
              <button className="button sm" disabled={!!busy} onClick={() => void act('library', { action: 'copyFile', id: file.id }, '')}>复制文件</button>
              <button className="button sm" disabled={!!busy} onClick={() => void act('library', { action: 'filesRemove', id: file.id }, '')}>移除</button>
            </div>)}
          </section>
        </div>}
        {data && tab === 'skills' && skillSection === 'community' &&
          <SkillCommunity favorite={(name, url) => favoriteButton({ name, url })} loadRepos={loadCommunityRepos} openSource={url => void act('openCommunitySource', { url }, '')}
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
                      {favoriteButton({ name: skill.name, skillId: skill.id })}
                      {skill.githubSource && <button type="button" className="button sm" disabled={!!busy}
                        onClick={() => void checkSkill(skill.id, skill.name)}>检查更新</button>}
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
          {!!proxies.length && <section className="pool-metrics" aria-label="代理池概览">
            {([
              ['available', '可分配出口', exitTotal(proxies.filter(assignable)), allowSharedExit ? '允许多个账号共用' : '已排除占用的出口'],
              ['all', '独立出口', exitGroups.size, '共 ' + proxies.length + ' 条节点'],
              ['bound', '已绑定节点', proxies.filter(p => p.assignedTo).length, '查看关联账号'],
              ['failed', '检测失败', failedProxyCount, '含订阅缺失的节点'],
            ] as const).map(([key, label, count, caption]) => <button key={key} type="button"
              className={'surface pool-stat' + (proxyFilter === key ? ' chosen' : '')}
              onClick={() => { setProxyFilter(key); setSourceFilter('all'); setProxySearch('') }}>
              <span>{label}</span><strong>{count}</strong><small>{caption}</small>
            </button>)}
          </section>}
          <section className="surface clash-panel">
            <div className="clash-title">
              <h2>{sources.length ? `Clash 订阅（${sources.length}）` : 'Clash 节点'}</h2>
              {sources.length > 0 && <div className="clash-controls">
                <button className="button" disabled={!!busy} onClick={() => void act('syncClash', {}, '')}>
                  {sources.length > 1 ? '全部同步' : '同步'}
                </button>
                <button className="button" disabled={!!busy} aria-expanded={clashExpanded}
                  onClick={() => setClashExpanded(!clashExpanded)}>{clashExpanded ? '收起' : '管理订阅'}</button>
              </div>}
            </div>
            {sources.length > 0 && clashExpanded && <div className="clash-sources">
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
                  ['available', '可分配'],
                  ['bound', '已绑定'],
                  ['pending', '待检测'],

                  ['duplicate', '共用线路'],

                  ['failed', '检测失败'],
                  ['unbound', '未绑定'],
                  ['healthy', '已连通'],
                ] as const).map(([key, label]) => (
                  <button key={key} type="button"
                    className={proxyFilter === key ? 'filter-pill active' : 'filter-pill'}
                    onClick={() => setProxyFilter(key)}>{label} <span>{proxyFilterCounts[key]}</span></button>
                ))}
              </div>
              <label className="search"><Search size={16} /><input aria-label="搜索代理或节点" placeholder="节点、IP、账号或订阅"
                value={proxySearch} onChange={event => setProxySearch(event.target.value)} /></label>
            </div>
            <div className="toolbar proxy-actions-bar">
              <div className="summary">
                匹配 <strong>{filteredProxies.length}</strong> 条 · 显示 {shownProxies.length} 条
                <label className="pool-group"><input type="checkbox" checked={groupExits}
                  onChange={e => { setGroupExits(e.target.checked); setExpandedExits([]) }} />折叠同出口</label>
              </div>
              <div className="proxy-bulk-actions">
                {bestProxy && <button className="button sm" title={bestProxy.name + ' · ' + bestProxy.latencyMs + ' ms'}
                  onClick={() => setBinding(bestProxy)} disabled={!!busy}>推荐绑定 · {bestProxy.latencyMs} ms</button>}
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
                {filteredProxies.length !== proxies.length && <button type="button" className="button"
                  disabled={!!busy || !filteredProxies.some(p => !p.unavailable)}
                  onClick={() => void act('checkAllProxies', { ids: filteredProxies.map(p => p.id) }, '')}>
                  检测筛选项 ({filteredProxies.filter(p => !p.unavailable).length})</button>}
                <details className="pool-clean"><summary>清理全池</summary><div className="surface">
                {(['failed', 'duplicate', 'unbound'] as const).map(mode => {
                  const count = mode === 'duplicate' ? duplicateCleanCount
                    : proxies.filter(proxy => !proxy.assignedTo && (mode === 'unbound' || failed(proxy))).length
                  const label = mode === 'failed' ? '清理失败项' : mode === 'duplicate' ? '出口 IP 去重' : '清理未绑定'
                  return <button className="button" key={mode} disabled={!!busy || !count}
                    onClick={() => edit({ type: 'clean', mode, count })}>{count > 0 ? `${label} (${count})` : label}</button>
                })}
                </div></details>
              </div>
            </div>
          </div>}
          {proxies.length === 0 ? <Empty icon={<Network size={27} />} title="添加代理后即可绑定账号"
            text="支持带账密的 HTTP、SOCKS5 代理，也支持本机代理端口。"
            action={<button className="button primary" onClick={() => edit({ type: 'proxy' })}><Plus size={17} />添加代理</button>} />
            : shownProxies.length === 0 ? <div className="surface loading">没有符合条件的节点。
              <button className="button sm" onClick={() => { setProxySearch(''); setProxyFilter('all'); setSourceFilter('all') }}>重置筛选</button></div>
            : <div className="surface proxy-list">
              {shownProxies.map((proxy, index) => {
                const ip = proxy.exitIp || ''
                const siblings = groupExits && healthy(proxy) ? grouped.get(ip) || [] : []
                const expanded = expandedExits.includes(ip)
                const owner = ip && accounts.find(a => accountEffectiveIp.get(a.id) === ip || proxyById.get(a.proxyId || '')?.exitIp === ip)
                const nested = expanded && siblings.length > 1 && shownProxies[index - 1]?.exitIp === ip
                const foldTitle = (expanded ? '收起' : '展开') + '此出口的 ' + siblings.length + ' 条线路'
                return <article key={proxy.id} className={nested ? 'proxy-row pool-child' : 'proxy-row'}>
                  <div className="mini-mark"><Globe2 size={19} /></div>
                  <div className="proxy-name">
                    <div className="pool-node-title">
                      {siblings.length > 1 && !nested && <button className="exit-fold" type="button"
                        aria-expanded={expanded} aria-label={foldTitle + ' · ' + proxy.name} title={foldTitle}
                        onClick={() => setExpandedExits(expanded ? expandedExits.filter(k => k !== ip) : [...expandedExits, ip])}>
                        <ChevronRight size={16} /></button>}
                      <h2 title={proxy.name}>{proxy.name}</h2>
                    </div>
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
                      {proxy.assignedTo ? `已绑定 · ${proxy.assignedTo}` : owner && !allowSharedExit ? '出口已占用 · ' + owner.name : assignable(proxy) ? '可分配' : '未绑定'}
                    </span>
                    <small>{proxy.scheme === 'clash' ? 'Clash 节点' : proxy.authenticated ? '已加密凭据' : '无需认证'}</small>
                  </div>
                  <div className="proxy-detail" title={proxy.checkedAt ? new Date(proxy.checkedAt).toLocaleString() : undefined}>
                    {proxy.exitIp && !proxy.exitError
                      ? <div className="ip-copy-row">
                          <span className="mono">{proxy.exitIp}</span>
                          <button type="button" className="copy-inline" aria-label={'复制出口 IP ' + proxy.exitIp} title="复制出口 IP"
                            onClick={() => copyText('proxy-' + proxy.id, proxy.exitIp!)}>
                            {copiedKey === 'proxy-' + proxy.id ? <Check size={12} /> : <Copy size={12} />}
                          </button>
                        </div>
                      : <span>{proxy.exitError ? '检测失败' : '尚未检测'}</span>}
                    <div className="proxy-badges">
                      <small>出口 IP</small>
                      {proxy.latencyMs != null && !proxy.exitError && !proxy.unavailable &&
                        <span className={`pill ${proxy.latencyMs < 250 ? 'online' : proxy.latencyMs < 650 ? 'warn' : 'danger'}`}
                          title="通过此节点请求出口检测服务的 HTTPS 耗时">{proxy.latencyMs} ms</span>}
                    </div>
                    {proxy.exitError && <small className="check-failed">{proxy.exitError}</small>}
                  </div>
                  <div className="pool-actions">
                    <button className="button sm" disabled={!!busy || proxy.unavailable} onClick={() => void act('checkProxy', { id: proxy.id }, '已更新出口 IP。')}>检测</button>
                    <button className="button sm" type="button" disabled={!!busy || !ready(proxy)}
                      title={!ready(proxy) ? '请先检查节点状态' : '查看可绑定的账号'}
                      onClick={() => setBinding(proxy)}>绑定账号</button>
                  </div>
                  {proxy.scheme === 'clash'
                    ? <button className="icon-button" disabled={!!busy || !!proxy.assignedTo} aria-label={'移除 ' + proxy.name}
                      onClick={() => edit({ type: 'remove', entity: 'Proxy', id: proxy.id, name: proxy.name })}><Trash2 size={16} /></button>
                    : <button className="icon-button" aria-label={'编辑 ' + proxy.name} onClick={() => edit({ type: 'proxy', proxy })}><Pencil size={16} /></button>}
                </article>
              })}
            </div>}
          <div className="support-note"><CircleHelp size={16} />{allowSharedExit ? '已开启共用出口模式：多账号可共用同一节点或同一出口 IP，各自仍保留独立浏览器环境。' : '默认每条代理和每个出口 IP 仅绑定一个账号；如需共用可在上方开启「允许共用出口 IP」。'}</div>
        </>}

        {data && tab === 'settings' && <>
          <nav className="desk-actions project-tabs" aria-label="设置分类">
            {['通用与更新', '浏览器与网络', '数据与安全'].map(name => <button key={name} aria-pressed={setting === name}
              className={'button' + (setting === name ? ' primary' : '')} onClick={() => setSetting(name)}>{name}</button>)}
          </nav>
          <div hidden={setting !== '通用与更新'}>
          <section className="surface settings update-panel">
            <h2>Muse Desk · v{data.version}</h2>
            <label><input type="checkbox" checked={!!data.compact} onChange={event => void updateUi({ compact: event.target.checked })} /> 紧凑布局</label>
            <small className="hint">Ctrl+K 命令面板 · Ctrl+反引号 返回上一个账号 · {data.launcherAvailable ? 'Ctrl+Alt+K 全局唤起' : '全局快捷键不可用，可从托盘唤起'}</small>
            <label><input type="checkbox" checked={!!data.ui?.autoUpdate}
              onChange={e => void updateUi({ autoUpdate: e.target.checked })} /> 启动时及每 24 小时检查软件更新</label>
            <label><input type="checkbox" checked={!!data.ui?.autoQuota}
              onChange={e => void updateUi({ autoQuota: e.target.checked })} /> 在账号工作台自动同步额度（每小时，跳过已打开的内嵌页面）</label>
            <div><button className="button" disabled={updating || prepared} onClick={() => void checkVersion()}>
              {updating ? '处理中…' : '检查更新'}</button> <span role="status">{updateMessage}</span></div>
            {release?.newer && !prepared && <><pre>{release.notes || '暂无版本说明'}</pre>
              {release.digest ? <button className="button" disabled={updating}
                onClick={() => void installVersion(release.version)}>下载 v{release.version}，退出后安装</button> :
                <span>发布包缺少 SHA-256 校验值，无法自动安装。</span>}</>}
          </section>
          <Modes mode={data.ui?.performanceMode ?? 'balanced'} busy={!!busy} change={performanceMode => void updateUi({ performanceMode })} />
          </div>
          <div hidden={setting !== '浏览器与网络'}>
          <form className="surface settings" ref={browserForm} onSubmit={event => {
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
          </div>
          <div hidden={setting !== '数据与安全'}>
          <Maintenance data={data} commit={commitSnapshot} formatBytes={formatBytes} busy={!!busy}
            guide={() => { void updateUi({ guided: false }); setTab('accounts') }} />
          <section className="surface settings backup-panel">
            <h2>工作区备份</h2>
            <p className="hint">当前 Windows 用户可恢复账号、代理和额度记录。浏览器配置目录和 Muse 登录凭据单独保留。</p>
            <div className="backup-actions">
              <button className="button primary" disabled={!!busy} onClick={() => void act('exportBackup', {}, '')}>导出加密备份</button>
              <button className="button" disabled={!!busy} onClick={() => edit({ type: 'restore' })}>恢复备份</button>
            </div>
          </section>
          </div>
        </>}
      </main>

      {menu && menuAccount && !busy && <AccountMenu x={menu.x} y={menu.y} close={() => setMenu(undefined)}>
        <strong>{menuAccount.name}</strong>
        <button onClick={() => switchAccount(menuAccount)}>打开 Muse</button>
        <button onClick={() => run('detach', { id: menu.id })}>{menuAccount.floating ? '定位窗口' : '独立打开'}</button>
        <button onClick={() => run('refreshQuota', { id: menu.id })}>同步额度</button>
        <button onClick={() => run('pinAccount', { id: menu.id, pinned: !menuAccount.pinned })}>{menuAccount.pinned ? '取消置顶' : '置顶账号'}</button>
        {manual && ([-1, 1] as const).map(offset => {
          const target = shownAccounts[shownAccounts.indexOf(menuAccount) + offset]
          return <button key={offset} disabled={!target || !!target.pinned !== !!menuAccount.pinned}
            onClick={() => moveAccount(menu.id, target.id)}>{offset < 0 ? '上移' : '下移'}</button>
        })}
        <button onClick={() => edit({ type: 'review', account: menuAccount })}>设置复查提醒</button>
        <button onClick={() => edit({ type: 'account', account: menuAccount })}>编辑账号</button>
        <button className="menu-remove" onClick={() => edit({ type: 'remove', entity: 'Account', id: menu.id, name: menuAccount.name })}>移除账号</button>
      </AccountMenu>}

      {binding && <Modal onClose={() => setBinding(null)}>
        <header className="modal-heading"><h2 id="dialog-title">绑定账号</h2>
          <button className="icon-button" onClick={() => setBinding(null)} aria-label="关闭绑定"><X size={18} /></button></header>
        <p className="hint">{binding.name} · {binding.exitIp} · {allowSharedExit ? '允许共用' : '独享出口'}</p>
        <p className="hint">选择已关闭的账号。确认后将替换该账号原来的网络设置。</p>
        <form className="pool-bind" onSubmit={e => {
          e.preventDefault()
          const id = new FormData(e.currentTarget).get('account')
          const account = accounts.find(a => a.id === id)
          if (!account) return
          setBinding(null)
          void act('bindProxy', { id, proxyId: binding.id, exitIp: binding.exitIp, previous: account.proxyId }, '已为「' + account.name + '」绑定 ' + binding.name)
        }}>
          <div className="library-scroll">{accounts.map(a => {
            const reason = a.proxyId === binding.id ? '已绑定此节点' : a.running || a.embedded ? '请先关闭账号' :
              !canChooseProxy(binding, a) ? '出口已占用' : ''
            return <label key={a.id}><input required type="radio" name="account" value={a.id} disabled={!!reason} />
              <strong>{a.name}</strong><span>{reason || (proxyById.get(a.proxyId || '')?.name || '直连') + ' → ' + binding.name}</span></label>
          })}</div>
          <footer className="modal-footer">
            <button type="button" className="button" disabled={!assignable(binding)} onClick={() => {
              setBinding(null); edit({ type: 'account' }); setSelectedProxy(binding.id)
            }}>用此节点新增账号</button>
            <button className="button primary" disabled={!!busy || !accounts.some(a => !a.running && !a.embedded && a.proxyId !== binding.id && canChooseProxy(binding, a))}>确认绑定</button>
          </footer>
        </form>
      </Modal>}
      {parameters && <Modal onClose={() => setParameters(null)}>
        <header className="modal-heading"><h2 id="dialog-title">{parameters.source.name} · 填写参数</h2></header>
        <form onSubmit={e => {
          e.preventDefault()
          const values = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>
          const source = { ...parameters.source, values }
          setParameters(null)
          if (parameters.target) openWithSkill(source, parameters.target)
          else chooseSkillAccount(source)
        }}>
          <div className="library-scroll">{parameters.fields.map((key, i) =>
            <label className="field" key={key}>{key}<input name={key} required pattern=".*\S.*" autoFocus={i === 0} /></label>)}</div>
          <footer className="modal-footer"><button type="button" className="button" onClick={() => setParameters(null)}>取消</button>
            <button className="button primary">继续填入草稿</button></footer>
        </form>
      </Modal>}
      {versionInfo && <Modal onClose={() => setVersionInfo(null)}>
        <header className="modal-heading"><h2 id="dialog-title">{versionInfo.name} · {versionInfo.restore ? '恢复上一版' : '检查更新'}</h2></header>
        <p className="hint">{versionInfo.changes.length ? '以下文件与当前版本不同。替换前会保存完整本地版本，含个人修改。' : '当前内容与目标版本一致。'}</p>
        <div className="library-scroll">{versionInfo.changes.map(name => <p key={name}>{name}</p>)}</div>
        <footer className="modal-footer"><button className="button" onClick={() => setVersionInfo(null)}>关闭</button>
          {!versionInfo.restore && versionInfo.canRestore && <button className="button" disabled={!!busy}
            onClick={() => void checkSkill(versionInfo.id, versionInfo.name, true)}>查看上一版</button>}
          {!!versionInfo.changes.length && <button className="button primary" disabled={!!busy} onClick={() => {
            setVersionInfo(null); void act('updateSkill', { id: versionInfo.id, token: versionInfo.token, restore: versionInfo.restore }, '')
          }}>{versionInfo.restore ? '确认恢复' : '更新并备份'}</button>}
        </footer>
      </Modal>}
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
        <header className="modal-heading"><h2 id="dialog-title">命令面板</h2>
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
              : editor.type === 'context' ? '任务接续与导出'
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
          {editor.type === 'context' && <div className="handoff">
            <p className="hint">仅将上方确认过的文本填到目标账号草稿，不会自动发送。</p>
            <label className="field">接续账号<select name="target"><option value="">选择目标账号</option>
              {accounts.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
            <button type="button" className="button" disabled={!!busy} onClick={e => {
              const id = new FormData(e.currentTarget.form!).get('target')
              if (!id) { setDialogError('请选择目标账号。'); return }
              void act('handoff', { id, text: contextTextRef.current?.value }, '', true)
            }}>填入目标账号草稿</button>
          </div>}
          {editor.type === 'skill' && <>
            <label className="field">名称<input name="name" required maxLength={64} defaultValue={editor.skill?.name ?? ''} placeholder="例如 深度代码审查" autoFocus /></label>
            <label className="field">简介<input name="description" maxLength={200} defaultValue={editor.skill?.description ?? ''} placeholder="说明用途或触发场景（可选）" /></label>
            <p className="hint">正文中可用 {'{{商品名}}'}、{'{{风格}}'} 定义参数，使用时会自动生成填写表单。</p>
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
            <label className="field">个性头像<input name="avatar" maxLength={4} defaultValue={editor.account?.avatar} placeholder="输入首字、缩写或表情，留空使用默认图标" /></label>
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
                    </option>)}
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
        <strong>{ `已用 ${value}%`}</strong>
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

createRoot(document.getElementById('root')!).render(<Gate>{onLocked => <App onLocked={onLocked} />}</Gate>)
