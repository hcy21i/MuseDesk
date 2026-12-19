import {
  ArrowUpDown, ArrowUpRight, Bell, Check, Copy, LayoutGrid, List, LoaderCircle, Ellipsis,
  Pin, Plus, RotateCw, Search, ShieldAlert, Square, X, GripVertical
} from 'lucide-react'
import type { AccountSort, Account, Tab } from './types'
import { MuseIcon, QuotaBar, Empty } from './components'
import { names, formatDate, reviewDue, getExtraQuota, remaining } from './format'
import type { WorkspaceState } from './useWorkspace'
import type { AccountModel } from './accountModel'
import type { AccountList } from './useAccountList'

type Props = {
  workspace: WorkspaceState
  model: AccountModel
  list: AccountList
  setTab: (tab: Tab) => void
  switchAccount: (account: Account) => void
}

export function AccountsPage({ workspace, model, list, setTab, switchAccount }: Props) {
  const { busy, quotaRunning, openingId, refreshingQuotaId, copiedKey, accountView, edit, updateUi, copyText, act, run } = workspace
  const { accounts, now, accountMeta, allowSharedExit, attention, failures, recentQuotas, recommended,
          freshIds, activeCount } = model
  const { batch, setBatch, selected, select, setGroupName, groupName, setMenu, drag, dropId, setDropId,
          setSearch, search, setAccountFilter, accountFilter, accountSort, setAccountSort, setAccountGroup,
          accountGroup, accountFilterCounts, groups, shownAccounts, chosen, manual, moveAccount } = list

  function hasSyncIssue(a: Account) {
    const meta = accountMeta.get(a.id)!
    return !!(a.syncError || meta.proxy?.exitError || meta.proxy?.museCheck?.ok === false)
  }
  function syncTooltip(a: Account) {
    return a.syncedQuotaAt ? `上次同步 ${formatDate(a.syncedQuotaAt)}` : '尚未同步额度'
  }
  function syncLabel(a: Account) {
    const meta = accountMeta.get(a.id)!
    const problem = a.syncError?.startsWith('出口 IP 已从') ? '出口变化，请确认线路' : a.syncError
    const network = meta.proxy?.exitError ? '出口检测失败' : meta.proxy?.museCheck?.ok === false ? 'Muse 不可达' : ''
    if (!problem && !network) return null
    return <div className="sync-label">
      {network && <strong>{network}</strong>}
      {problem && <div className="sync-warning">
        <span>{problem}</span>
        <button type="button" className="button sm" disabled={quotaRunning || !!busy}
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
      <span>周额度 · 暂未获取</span>
    </div>
    if (!freshIds.has(a.id)) return <div className="quota-history">
      <QuotaBar value={used} compact variant="history" detail="历史记录" />
      {extra && <small className="quota-history-extra">额外 · {extra.remaining || (extra.used != null ? '已用 ' + extra.used + '%' : extra.raw)}</small>}
    </div>
    return <>
      <QuotaBar value={used} compact />
      {a.review?.quotaReset && <small className="quota-reset-line">重置 · {formatDate(a.review.quotaReset)}</small>}
      {extra?.used != null
        ? <QuotaBar value={extra.used} compact variant="extra"
            label={extra.neverExpires ? '额外额度 · 从不过期' : '额外额度'}
            detail={extra.remaining ?? undefined} />
        : extra && <div className="quota-extra-inline"><span>额外额度</span>
            <small>{extra.remaining || extra.raw}</small></div>}
    </>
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

  const recordedValues = recentQuotas.map(account => account.review?.quotaUsed).filter((value): value is number => value != null)
  const avgUsed = recordedValues.length > 0
    ? Math.round(recordedValues.reduce((sum, v) => sum + v, 0) / recordedValues.length)
    : null
  const avgRemaining = avgUsed != null ? Math.max(0, 100 - avgUsed) : null
  const upcomingReset = recentQuotas
    .filter(account => !!account.review?.quotaReset && Date.parse(account.review.quotaReset) > now)
    .sort((a, b) => Date.parse(a.review!.quotaReset!) - Date.parse(b.review!.quotaReset!))[0]
  return <>
    {failures.length > 0
      ? <div className="status-strip warn" role="status">
          <span><Bell size={14} />{failures.length} 个账号同步失败{attention.length > failures.length ? ` · 共 ${attention.length} 个需关注` : ''}</span>
          <div className="status-strip-actions">
            <button type="button" className="button sm" disabled={quotaRunning || !!busy}
              onClick={() => void act('refreshAllQuotas', { mode: 'failed' }, '')}>重试失败项</button>
            <button type="button" className="button ghost sm" onClick={() => setAccountFilter('attention')}>查看</button>
          </div>
        </div>
      : recommended && <div className="status-strip">
          <span>推荐 · <strong>{recommended.name}</strong>　周额度剩 {100 - recommended.review!.quotaUsed!}%</span>
          <button type="button" className="button sm" disabled={!!busy} onClick={() => switchAccount(recommended)}>立即使用</button>
        </div>}
    <div className="toolbar account-toolbar">
      {accounts.length > 0 ? <div className="filter-pills account-filters" role="group" aria-label="按状态筛选账号">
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
        {avgRemaining != null && <button type="button" className="quota-avg-chip"
          title={upcomingReset ? '即将重置 · ' + upcomingReset.name : '查看额度趋势'}
          onClick={() => setTab('quota')}>均剩 {avgRemaining}%</button>}
      </div> : <div />}
      <div className="toolbar-controls">
        <label className="search"><Search size={15} /><input placeholder="搜索账号、节点或 IP" aria-label="搜索账号、节点或 IP"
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
        {accounts.length > 0 && <button className={'button' + (batch ? ' primary' : '')} disabled={!!busy} onClick={() => {
          setBatch(!batch); select([]); setGroupName('')
        }}>{batch ? '完成' : '批量'}</button>}
      </div>
    </div>
    {batch && <fieldset className="surface batch-strip" disabled={!!busy}>
      <label><input type="checkbox" checked={!!shownAccounts.length && chosen.length === shownAccounts.length}
        onChange={e => select(e.target.checked ? shownAccounts.map(a => a.id) : [])} /> 当前筛选 · 已选 {chosen.length}</label>
      <button className="button sm" disabled={!chosen.length} onClick={() => run('editAccounts', { action: 'pin', ids: chosen })}>置顶</button>
      <button className="button sm" disabled={quotaRunning || !chosen.length} onClick={() => run('editAccounts', { action: 'unpin', ids: chosen })}>取消置顶</button>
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
                    {names[account.browser]}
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
              <div className="account-row-quota" title={syncTooltip(account)}>
                  {quotaDisplay(account)}
                  {hasSyncIssue(account) && syncLabel(account)}
                  {account.review?.reviewAt && reviewDue(account.review, now) && <small className="check-failed">
                    {remaining(account.review.reviewAt, now)}
                  </small>}
                </div>
                <div className="account-row-actions">
                  <button className="button action sm" disabled={!!busy} onClick={() => void act('openEmbedded', { id: account.id }, '')}>
                    {isOpening ? <LoaderCircle size={14} className="spin" /> : <>{account.embedded ? '切换' : '打开'}<ArrowUpRight size={14} /></>}
                  </button>
                  {account.embedded && <button className="icon-button outlined sm" disabled={!!busy} title="关闭内嵌页面"
                    aria-label={'关闭内嵌页面 ' + account.name} onClick={() => void act('closeEmbedded', { id: account.id }, '')}><X size={14} /></button>}
                  {account.running && <button className="icon-button outlined sm" disabled={!!busy} title="关闭窗口"
                    aria-label={'关闭 ' + account.name} onClick={() => void act('closeAccount', { id: account.id }, '')}><Square size={14} /></button>}
                  <button type="button" className="icon-button outlined sm" disabled={quotaRunning || !!busy} title="更新额度"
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
          const hasWarningPills = account.review?.sessionState === 'needsLogin' || !!meta.proxy?.unavailable || (meta.ipConflict && !allowSharedExit)
          const dueReview = !!account.review?.reviewAt && reviewDue(account.review, now)
          const subtitleParts = [
            account.group,
            account.review?.planName,
            names[account.browser],
            account.language,
          ].filter(Boolean)

          return (
            <article className={'card surface' + (meta.needsAttention ? ' card-attention' : '')} key={account.id} {...itemProps(account)}>
              <div className="card-top">
                <div className="drag-avatar">{handle(account)}{avatar(account)}</div>
                <div className="identity">
                  <h2 title={account.name}>
                    <span className={`status-dot ${meta.statePill.tone === 'online' ? 'online' : meta.statePill.tone === 'warn' ? 'suspended' : ''}`}
                      title={meta.statePill.label} aria-hidden="true" />
                    {account.name}{account.floating && (account.combined ? ' · 组合窗口' : ' · 独立窗口')}{account.unread && <Bell size={13} aria-label="回复已结束" />}
                  </h2>
                  <span title={subtitleParts.join(' · ')}>
                    {meta.isActive && <span className={`state-text ${meta.statePill.tone}`}>{meta.statePill.label}</span>}
                    {subtitleParts.join(' · ')}
                  </span>
                </div>
                {more(account)}
              </div>
              {hasWarningPills && <div className="card-pills">
                {account.review?.sessionState === 'needsLogin' && <span className="pill danger">需要登录</span>}
                {meta.proxy?.unavailable && <span className="pill danger">节点不可用</span>}
                {meta.ipConflict && !allowSharedExit && <span className="pill warn"
                  title="与另一个账号使用了相同的出口 IP">
                  <ShieldAlert size={12} />同出口 IP
                </span>}
              </div>}
              {account.note && <p className="note note-clamp" title={account.note}>{account.note}</p>}
              <div className="card-quotas" title={syncTooltip(account)}>{quotaDisplay(account)}</div>
              <div className="card-net-line">
                <span className="card-proxy-name" title={meta.proxy ? meta.proxy.name : '直连（忽略系统代理）'}>
                  {meta.proxy ? meta.proxy.name : '直连'}
                </span>
                {meta.effectiveIp && <button type="button" className="copy-inline mono" title="点击复制出口 IP"
                  onClick={() => copyText('acc-' + account.id, meta.effectiveIp!)}>
                  {meta.drifted && '原出口 '}
                  <span>{meta.effectiveIp}</span>
                  {copiedKey === 'acc-' + account.id ? <Check size={11} /> : <Copy size={11} />}
                </button>}
              </div>
              {(meta.drifted || dueReview || hasSyncIssue(account)) && <div className="card-alert">
                {meta.drifted && <small className="check-failed">出口已变化 · 最新 {meta.proxy?.exitIp}</small>}
                {dueReview && <small className="check-failed">复查提醒 · {remaining(account.review!.reviewAt!, now)}</small>}
                {hasSyncIssue(account) && syncLabel(account)}
              </div>}
              <div className="card-actions">
                <button className="button action" disabled={!!busy} onClick={() => void act('openEmbedded', { id: account.id }, '')}>
                  {isOpening
                    ? <><LoaderCircle size={15} className="spin" />正在打开…</>
                    : <>{account.embedded ? '切换到账号' : '打开 Muse'}<ArrowUpRight size={16} /></>}
                </button>
                {account.embedded && <button className="icon-button outlined" disabled={!!busy} title="关闭内嵌页面"
                  aria-label={'关闭内嵌页面 ' + account.name} onClick={() => void act('closeEmbedded', { id: account.id }, '')}><X size={15} /></button>}
                {account.running && <button className="icon-button outlined" disabled={!!busy} title="关闭窗口" aria-label={'关闭 ' + account.name}
                  onClick={() => void act('closeAccount', { id: account.id }, '')}><Square size={15} /></button>}
                <button type="button" className="icon-button outlined" disabled={quotaRunning || !!busy} title="更新额度"
                  aria-label={'更新 ' + account.name + ' 的额度'} onClick={() => void act('refreshQuota', { id: account.id }, '')}>
                  <RotateCw size={15} className={refreshingQuotaId === account.id ? 'spin' : ''} />
                </button>
              </div>
            </article>
          )
        })}</div>}
  </>
}
