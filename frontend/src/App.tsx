import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Bookmark, Camera, History, ArrowLeft, ArrowRight, Bell, Check, Copy, FileText,
  FolderPlus, Layers3, LoaderCircle, Monitor, Moon, Network, Ellipsis, Plus, Power, RotateCw,
  Search, Settings2, Sparkles, Square, Sun, Upload, X, LockKeyhole, PanelsTopLeft,
  ChartColumn
} from 'lucide-react'
import { request } from './bridge'
import { AccountMenu, Inbox, QuotaCenter } from './dashboard'
import { Windows } from './windows'
import type { Account, Tab } from './types'
import { MuseIcon, MuseDeskMark, QuotaBar, Modal } from './components'
import { ErrorBoundary } from './ErrorBoundary'
import { names } from './format'
import { useAutoQuota } from './useAutoQuota'
import { useWorkspace } from './useWorkspace'
import { accountModel } from './accountModel'
import { useAccountList } from './useAccountList'
import { AccountsPage } from './AccountsPage'
import { useProxyFilters } from './useProxyFilters'
import { ProxiesPage } from './ProxiesPage'
import { useSkillLibrary } from './useSkillLibrary'
import { SkillsPage } from './SkillsPage'
import { useUpdates } from './useUpdates'
import { SettingsPage } from './SettingsPage'
import { EditorDialog } from './EditorDialog'

const tabs = [
  { id: 'accounts', label: '账号工作台', icon: Layers3 },
  { id: 'windows', label: '窗口与性能', icon: PanelsTopLeft },
  { id: 'quota', label: '额度中心', icon: ChartColumn },
  { id: 'skills', label: 'Skill 社区', icon: Sparkles },
  { id: 'proxies', label: 'IP 与代理池', icon: Network },
  { id: 'inbox', label: '通知中心', icon: Bell },
  { id: 'settings', label: '设置', icon: Settings2 },
] as const

const navItems: { id: Tab; label: string; icon: typeof Layers3; match: Tab[] }[] = [
  { id: 'accounts', label: '账号', icon: Layers3, match: ['accounts', 'quota', 'windows'] },
  { id: 'proxies', label: '代理池', icon: Network, match: ['proxies'] },
  { id: 'skills', label: 'Skill 社区', icon: Sparkles, match: ['skills'] },
  { id: 'settings', label: '设置', icon: Settings2, match: ['settings'] },
]

const accountSubTabs: { id: Tab; label: string }[] = [
  { id: 'accounts', label: '工作台' },
  { id: 'quota', label: '额度' },
  { id: 'windows', label: '窗口排列' },
]

export function App({ onLocked }: { onLocked: () => void }) {
  const [tab, setTab] = useState<Tab>('accounts')
  const [inboxOpen, setInboxOpen] = useState(false)
  const inboxRef = useRef<HTMLDivElement>(null)
  const [setting, setSetting] = useState('通用与更新')
  const [quickOpen, setQuickOpen] = useState(false)
  const [quickIndex, setQuickIndex] = useState(0)
  const [history, setHistory] = useState<string[]>([])
  const [quickSearch, setQuickSearch] = useState('')
  const quickInput = useRef<HTMLInputElement>(null)
  const collapsedBeforeQuickRef = useRef(false)
  const [privacy, setPrivacy] = useState(false)
  const filters = useProxyFilters()
  const workspace = useWorkspace(filters.reset)
  const { data, setNotice, notice, busy, editor, edit, act, run, dark, themePref, railCollapsed, setRailCollapsed,
          commitSnapshot, updateUi, copyText, copiedKey, openingId, quotaProgress, cancelQuotaRefresh,
          sync, scheduleQuota, quotaRunning, prepareContext, setSelectedProxy } = workspace
  const { binding, setBinding, setProxySearch, setSourceFilter, setProxyFilter, setClashFilter, setClashExclude } = filters
  const updates = useUpdates(data)
  const { release, prepared, checkVersion } = updates
  const [minute, setMinute] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => { if (!document.hidden) setMinute(v => v + 1) }, 60000)
    return () => clearInterval(timer)
  }, [])
  const now = useMemo(() => Date.now(), [minute])
  const model = useMemo(() => accountModel(data, now), [data, now])
  const { accounts, activeAccount, accountEffectiveIp, proxies, proxyById, allowSharedExit, accountMeta,
          canChooseProxy, assignable, failedProxyCount, attention, freshIds, activeCount } = model
  const list = useAccountList(tab, model, workspace)
  const { menu, setMenu, menuAccount, manual, moveAccount, shownAccounts } = list
  const library = useSkillLibrary(workspace, model, setTab)
  const { skills, favorites, bookmarks, files, skillSection, setSkillSection, parameters, setParameters,
          versionInfo, setVersionInfo, skillTarget, setSkillTarget, openWithSkill, checkSkill, useSkill,
          chooseSkillAccount } = library
  const unread = data?.notifications.filter(n => !n.read).length ?? 0
  const overlayOpen = !!(menu || binding || parameters || versionInfo || skillTarget || inboxOpen)
  const inAccounts = tab === 'accounts' || tab === 'quota' || tab === 'windows'
  const floatingCount = accounts.filter(a => a.floating).length
  useEffect(() => {
    if (!inboxOpen) return
    const onPointerDown = (event: PointerEvent) => {
      if (inboxRef.current && !inboxRef.current.contains(event.target as Node)) setInboxOpen(false)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setInboxOpen(false)
    }
    window.addEventListener('pointerdown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('pointerdown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [inboxOpen])
  async function lockDesk() {
    setInboxOpen(false)
    try {
      await request('lock')
      onLocked()
    } catch (error) { setNotice({ text: (error as Error).message, error: true }) }
  }
  useEffect(() => {
    if (!quickOpen) return
    const frame = requestAnimationFrame(() => quickInput.current?.focus())
    return () => cancelAnimationFrame(frame)
  }, [quickOpen, railCollapsed])

  useEffect(() => { setClashFilter(data?.clash.filter ?? '') }, [data?.clash.filter])
  useEffect(() => { setClashExclude(data?.clash.exclude ?? '') }, [data?.clash.exclude])
  const title = inAccounts ? '账号' : tabs.find(item => item.id === tab)?.label
  const descriptions = {
    windows: '',
    quota: '',
    inbox: '额度变化与同步提醒。',
    accounts: '',
    skills: skillSection === 'community' ? '浏览公开 Skill 与 GitHub 热门仓库。' : '管理本地 Skill 与收藏。',
    proxies: '为账号绑定代理并检查出口 IP。',
    settings: '更新、同步、浏览器与备份。',
  }

  useEffect(() => {
    const id = data?.activeEmbedded
    if (id) {
      setInboxOpen(false)
      setHistory(old => [id, ...old.filter(value => value !== id)].slice(0, 10))
    }
  }, [data?.activeEmbedded])
  const previous = history.map(id => accounts.find(a => a.id === id)).find(a => a && a.id !== activeAccount?.id)
  const canSleepOthers = accounts.some(account => account.id !== activeAccount?.id && account.embedded && !account.suspended)
  const hasOtherEmbedded = accounts.some(account => account.id !== activeAccount?.id && account.embedded)

  function openQuickPicker() {
    setInboxOpen(false)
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

  useAutoQuota(
    !!data?.ui?.autoQuota && !data.interrupted && !activeAccount && !busy &&
      !editor && !overlayOpen && !quickOpen && !privacy && tab === 'accounts',
    accounts.filter(account => !account.embedded).length, scheduleQuota,
  )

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

  async function goTo(page: Tab, refresh = false) {
    closeQuickPicker()
    if (activeAccount) await act('leaveEmbedded', {}, '')
    if (page === 'inbox') {
      setInboxOpen(true)
      return
    }
    setInboxOpen(false)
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
      if (key === 'status') void sync().catch(() => {})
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
    <label className="field"><input aria-label="搜索命令" ref={quickInput} value={quickSearch} placeholder="搜索账号、代理、Skill 或操作"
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
          {navItems.map(({ id, label, match }) => {
            const active = match.includes(tab)
            const badge = id === 'settings' && release?.newer && !prepared ? { text: '新', tone: 'online' }
              : id === 'accounts' && attention.length > 0 ? { text: attention.length, tone: 'danger' }
              : id === 'accounts' && activeCount > 0 ? { text: activeCount, tone: 'online' }
              : id === 'proxies' && failedProxyCount > 0 ? { text: failedProxyCount, tone: 'warn' }
              : null
            return (
              <button key={id} className={active ? 'nav active' : 'nav'} aria-current={active ? 'page' : undefined}
                onClick={() => { setTab(id); setInboxOpen(false); setNotice(undefined) }}>
                <span className="nav-label">{label}</span>
                {badge && <span className={`nav-badge ${badge.tone}`}>{badge.text}</span>}
              </button>
            )
          })}
        </nav>
        <div className="sidebar-bottom">
          <div className="theme-switch" role="group" aria-label="界面主题">
            {([
              ['light', '浅色', '浅色主题'],
              ['dark', '深色', '深色主题'],
              ['system', '自动', '跟随 Windows 系统主题'],
            ] as const).map(([mode, label, tip]) => (
              <button key={mode} type="button"
                className={themePref === mode ? 'theme-opt active' : 'theme-opt'}
                aria-pressed={themePref === mode}
                aria-label={tip}
                title={tip}
                onClick={() => void updateUi({ theme: mode })}>
                <span>{label}</span>
              </button>
            ))}
          </div>
          <button className="nav quiet-nav" disabled={!!busy || !!editor || quickOpen} onClick={() => setPrivacy(true)}>
            <span className="nav-label">隐私概览</span></button>
          {data?.hasPassword && <button className="nav quiet-nav" disabled={!!busy} onClick={lockDesk}>
            <span className="nav-label">锁定工作台</span></button>}
          <button className="nav quiet-nav" disabled={!data || !!busy} onClick={() => void act('hideToTray', {}, '')}>
            <span className="nav-label">收起到托盘</span>
          </button>
        </div>
      </aside>

      <main className="workspace">
        <header className="heading">
          <div><h1>{title}</h1><p>{descriptions[tab]}</p></div>
          <div className="heading-actions">
            {inAccounts && <>
              {tab !== 'windows' && accounts.length > 0 && (quotaRunning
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
            </>}
            {tab === 'skills' && skillSection === 'local' && <>
              <button type="button" className="button" disabled={!data || !!busy}
                onClick={() => void act('importSkillFiles', {}, '')}><Upload size={16} />导入文件</button>
              <button type="button" className="button" disabled={!data || !!busy}
                onClick={() => void act('importSkillFolder', {}, '')}><FolderPlus size={16} />导入文件夹</button>
              <button type="button" className="button primary" disabled={!data || !!busy}
                onClick={() => edit({ type: 'skill' })}><Plus size={18} />新建 Skill</button>
            </>}
            {tab === 'proxies' && <button className="button primary" disabled={!data || !!busy}
              onClick={() => edit({ type: 'proxy' })}>
              <Plus size={18} />添加代理
            </button>}
            {data && <div className="inbox-anchor" ref={inboxRef}>
              <button type="button" className={inboxOpen ? 'icon-button outlined inbox-trigger active' : 'icon-button outlined inbox-trigger'}
                aria-label={unread ? `通知中心（${unread} 条未读）` : '通知中心'}
                aria-expanded={inboxOpen}
                title="通知中心"
                onClick={() => setInboxOpen(open => !open)}>
                <Bell size={17} />
                {unread > 0 && <span className="inbox-count">{unread > 99 ? '99+' : unread}</span>}
              </button>
              {inboxOpen && <div className="surface inbox-popover" role="dialog" aria-label="通知中心">
                <div className="inbox-popover-head">
                  <strong>通知中心</strong>
                  <button type="button" className="icon-button" aria-label="关闭通知中心" onClick={() => setInboxOpen(false)}><X size={16} /></button>
                </div>
                <div className="inbox-popover-body">
                  <Inbox data={data} run={run} busy={!!busy} />
                </div>
              </div>}
            </div>}
          </div>
        </header>

        {inAccounts && <div className="sub-tabs" role="tablist" aria-label="账号视图">
          {accountSubTabs.map(item => {
            const count = item.id === 'windows' && floatingCount > 0 ? floatingCount : null
            return (
              <button key={item.id} type="button" role="tab"
                className={tab === item.id ? 'sub-tab active' : 'sub-tab'}
                aria-selected={tab === item.id}
                onClick={() => { setTab(item.id); setNotice(undefined) }}>
                {item.label}
                {count !== null && <span className="sub-tab-count live">{count}</span>}
              </button>
            )
          })}
        </div>}

        {noticeView}

        {data?.interrupted && <section className="surface desk-card welcome">
          <h2>上次运行未正常结束</h2>
          <small>已重新读取本地工作区，自动额度同步暂时暂停。请核对账号信息。若数据不完整，可到设置恢复备份。</small>
          <div className="desk-actions">
            <button className="button primary" disabled={!!busy} onClick={() => void act('resumeSession', {}, '已恢复正常运行。')}>继续使用</button>
            <button className="button" onClick={() => { setSetting('数据与安全'); setTab('settings') }}>查看诊断与备份</button>
          </div>
        </section>}
        <ErrorBoundary scope="page" resetKey={tab} onReset={() => setTab('accounts')}>
        {data && tab === 'windows' && <Windows data={data} busy={!!busy} run={run} change={performanceMode => void updateUi({ performanceMode })} />}
        {data && tab === 'quota' && <QuotaCenter accounts={accounts} fresh={freshIds} run={run} now={now} busy={!!busy} />}
        {data && tab === 'inbox' && <Inbox data={data} run={run} busy={!!busy} />}
        {data && tab === 'accounts' && !data.guided && <section className="surface desk-card welcome">
          <div className="desk-line"><h2>开始使用 Muse Desk</h2>
            <button className="button sm" onClick={() => void updateUi({ guided: true })}>收起引导</button></div>
          <div className="desk-actions">
            <button className="button" disabled={!!busy} onClick={() => edit({ type: 'account' })}>1　添加账号</button>
            <button className="button" disabled={!!busy || !accounts.length} onClick={() => switchAccount(accounts[0])}>2　打开 Muse 并登录</button>
          </div>
          <small>账号名仅作本地标识。需要独立线路时先到「代理池」添加代理。登录后可用顶部的分离按钮同时查看多个账号。</small>
        </section>}
        {!data && <div className="surface loading" role="status">{notice?.error ? <>
          工作区加载失败。若配置损坏，可选择加密备份恢复，损坏的原文件会保存在 backups 目录。
          <button className="button" disabled={!!busy} onClick={() => void act('recoverSettings', { lastClean: true }, '已恢复上次正常退出时的配置。')}>恢复上次正常配置</button>
          <button className="button" disabled={!!busy} onClick={() => void act('recoverSettings', {}, '已恢复工作区。')}>选择备份恢复</button>
          <button className="button" onClick={() => void act('openDataDir', {}, '')}>打开数据目录</button>
        </> : '正在连接本地工作区…'}</div>}

        {data && tab === 'accounts' &&
          <AccountsPage workspace={workspace} model={model} list={list} setTab={setTab} switchAccount={switchAccount} />}
        {data && tab === 'skills' && <SkillsPage workspace={workspace} library={library} accounts={accounts} />}
        {data && tab === 'proxies' && <ProxiesPage data={data} workspace={workspace} model={model} filters={filters} />}
        {data && tab === 'settings' &&
          <SettingsPage data={data} workspace={workspace} updates={updates} setting={setting} setSetting={setSetting} setTab={setTab} />}
        </ErrorBoundary>
      </main>

      {menu && menuAccount && !busy && <AccountMenu x={menu.x} y={menu.y} close={() => setMenu(undefined)}>
        <strong>{menuAccount.name}</strong>
        <button onClick={() => switchAccount(menuAccount)}>打开 Muse</button>
        <button onClick={() => run('openAccount', { id: menu.id })}>外部浏览器</button>
        <button onClick={() => run('detach', { id: menu.id })}>{menuAccount.floating ? '定位窗口' : '独立打开'}</button>
        <button disabled={quotaRunning} onClick={() => run('refreshQuota', { id: menu.id })}>同步额度</button>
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
      {editor && data && <EditorDialog data={data} editor={editor} workspace={workspace} model={model} groups={list.groups} />}
    </div>
  )
}
