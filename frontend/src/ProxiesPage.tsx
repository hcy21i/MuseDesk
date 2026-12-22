import { useEffect, useState } from 'react'
import { ChevronRight, X, Check, Copy, Network, Pencil, Plus, Search, ShieldAlert, Trash2 } from 'lucide-react'
import { request } from './bridge'
import type { Proxy, Snapshot } from './types'
import { Empty, Modal } from './components'
import { formatDate } from './format'
import type { WorkspaceState } from './useWorkspace'
import type { AccountModel } from './accountModel'
import type { ProxyFilters } from './useProxyFilters'

type Diagnostic = { label: string; state: 'ok' | 'fail' | 'skip' | 'warn'; detail: string }
const verdict = { ok: '通过', fail: '失败', skip: '未执行', warn: '已回退' }

type Props = { data: Snapshot; workspace: WorkspaceState; filters: ProxyFilters; model: AccountModel }

export function ProxiesPage({ data, workspace, filters, model }: Props) {
  const [report, setReport] = useState<{ id: string; rows?: Diagnostic[]; error?: string }>()
  async function diagnose(id: string) {
    const pending = { id }
    setReport(pending)
    workspace.setBusy('diagnoseProxy')
    try {
      const rows = await request<Diagnostic[]>('diagnoseProxy', { id })
      setReport(current => current === pending ? { id, rows } : current)
    } catch (error) {
      setReport(current => current === pending ? { id, error: (error as Error).message } : current)
    } finally {
      workspace.setBusy('')
    }
  }
  const { proxySearch, setProxySearch, sourceFilter, setSourceFilter, clashFilter, setClashFilter,
          clashExclude, setClashExclude, clashExpanded, setClashExpanded, groupExits, setGroupExits,
          expandedExits, setExpandedExits, setBinding, proxyFilter, setProxyFilter, profile, setProfile,
          profiles, setProfiles } = filters
  const { busy, copiedKey, edit, updateUi, copyText, act, progress } = workspace
  const { sources, proxies, accounts, exitCounts, exitGroups, proxyById, accountEffectiveIp, allowSharedExit,
          duplicateCleanCount, healthy, failed, assignable, unusedExit, ready, failedProxyCount } = model

  useEffect(() => {
    let active = true
    request<{ name: string; path: string }[]>('listClashProfiles').then(
      items => { if (active) setProfiles(items) }, () => { if (active) setProfiles([]) },
    )
    return () => { active = false }
  }, [])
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
  const manualProxyCount = proxies.filter(proxy => proxy.scheme !== 'clash').length
  const sourceScopedProxies = proxies.filter(proxy => {
    if (sourceFilter === 'all') return true
    if (sourceFilter === 'manual') return proxy.scheme !== 'clash'
    return proxy.scheme === 'clash' && (proxy.source || data?.clash.source || '').toLowerCase() === sourceFilter.toLowerCase()
  })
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

  return <>
    {report && <Modal wide onClose={() => setReport(undefined)}>
      <header className="modal-heading"><h2 id="dialog-title">代理深度检测</h2>
        <button type="button" className="icon-button" aria-label="关闭检测" onClick={() => setReport(undefined)}><X size={18} /></button>
      </header>
      <div className="modal-body" aria-live="polite">
        <p className="hint">{proxyById.get(report.id)?.name} · 仅诊断，不修改绑定或历史检测结果。</p>
        {report.error ? <p role="alert">{report.error}</p> : report.rows ? report.rows.map(row =>
          <div className="diagnostic-row" key={row.label}>
            <span className={'pill ' + ({ ok: 'online', fail: 'danger', warn: 'warn', skip: 'muted' })[row.state]}>
              {row.state === 'skip' && row.detail !== '未执行' ? '说明' : verdict[row.state]}
            </span>
            <div><strong>{row.label}</strong><div className="hint">{row.detail}</div></div>
          </div>) : <p role="status">正在检测代理连接、Muse HTTPS 和出口 IP…</p>}
      </div>
      <footer className="modal-footer">
        <button className="button" onClick={() => setReport(undefined)}>关闭</button>
        <button className="button primary" disabled={!!busy} onClick={() => void diagnose(report.id)}>重新检测</button>
      </footer>
    </Modal>}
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

            ['failed', '出口失败'],
            ['unbound', '未绑定'],
            ['healthy', '出口可用'],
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
                    <span className="pill muted">{proxy.scheme === 'socks5h' ? (proxy.dnsMode === 'auto' ? 'SOCKS5 · 自动' : proxy.localDns || proxy.dnsMode === 'local' ? 'SOCKS5 · 本机 DNS' : 'SOCKS5') : proxy.scheme.toUpperCase()}</span>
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
              {proxy.scheme !== 'clash' && <small>{proxy.authenticated ? '已加密凭据' : '无需认证'}</small>}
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
              {proxy.latencyMs != null && !proxy.exitError && !proxy.unavailable &&
                <span className={`pill ${proxy.latencyMs < 250 ? 'online' : proxy.latencyMs < 650 ? 'warn' : 'danger'}`}
                  title="通过此节点请求出口检测服务的 HTTPS 耗时">{proxy.latencyMs} ms</span>}
              {proxy.museCheck?.error && <small className="check-failed">Muse · {proxy.museCheck.error}</small>}
              {proxy.exitError && <small className="check-failed">{proxy.exitError}</small>}
            </div>
            <div className="pool-actions">
              <button className="button sm" disabled={!!busy || proxy.unavailable} onClick={() => void act('checkProxy', { id: proxy.id }, '已更新出口 IP。')}>测出口</button>
              <button className="button sm" type="button" disabled={!!busy || proxy.unavailable}
                title="通过此代理验证 Muse 的 HTTPS 连接，不登录账号"
                onClick={() => void act('checkMuse', { id: proxy.id }, '')}>测 Muse</button>
              <button className="button sm" type="button" disabled={!!busy || proxy.unavailable}
                onClick={() => void diagnose(proxy.id)}>深度检测</button>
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
  </>
}
