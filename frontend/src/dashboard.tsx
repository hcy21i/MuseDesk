import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Bell, Check, ChevronRight, RotateCw, TrendingUp } from 'lucide-react'
import type { Snapshot } from './main'

type Account = Snapshot['accounts'][number]
export type EventItem = { id: string; accountId: string; at: string; message: string; error: boolean; read: boolean }
type Run = (command: string, payload: object) => void

const time = (at?: string | null) => at ? new Date(at).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '暂无'
function dateKey(date: Date) {
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-')
}

export function QuotaCenter({ accounts, fresh, busy, run, now }: {
  accounts: Account[]; fresh: Set<string>; busy: boolean; run: Run; now: number
}) {
  const [range, setRange] = useState(7)
  const [id, select] = useState('')
  const [query, search] = useState('')
  const remaining = (a: Account) => fresh.has(a.id) && a.review?.quotaUsed != null ? 100 - a.review.quotaUsed : -1
  const ranked = [...accounts].sort((a, b) => remaining(b) - remaining(a))
  const shown = ranked.filter(a => [a.name, a.group].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const current = shown.find(a => a.id === id) || shown[0]
  const values = ranked.map(remaining).filter(n => n >= 0)
  const days = Array.from({ length: range }, (_, i) => {
    const day = new Date(now)
    day.setDate(day.getDate() - range + 1 + i)
    const key = dateKey(day)
    return { key, point: current?.quotaHistory?.find(p => p.day === key) }
  })
  const recorded = days.flatMap(day => day.point ? [100 - day.point.used] : [])
  const change = recorded.at(-1)! - recorded[0]
  return <>
    <div className="metrics">
      <div><span>有效读数</span><b>{values.length} / {accounts.length}</b></div>
      <div><span>周额度平均剩余</span><b>{values.length ? Math.round(values.reduce((a, b) => a + b, 0) / values.length) + '%' : '—'}</b></div>
      <div><span>剩余 ≤ 10%</span><b>{values.filter(n => n <= 10).length}</b></div>
      <div><span>同步异常</span><b>{accounts.filter(a => a.syncError).length}</b></div>
    </div>
    <section className="surface desk-card">
      <div className="desk-line"><h2>周额度排名</h2><label className="search"><input aria-label="搜索额度账号" placeholder="查找账号或分组" value={query} onChange={e => search(e.target.value)} /></label></div>
      <small>排名与统计仅使用近一小时成功同步的读数。选择账号查看历史趋势。</small>
      {!shown.length && <p className="hint">{accounts.length ? '未找到匹配账号' : '在账号工作台添加账号后即可同步额度。'}</p>}
      <div className="rank-list">{shown.map(a => {
        const value = remaining(a)
        const reset = a.review?.quotaReset
        const hours = reset ? Math.ceil((Date.parse(reset) - now) / 3600000) : 0
        return <div className="rank-line" key={a.id}>
          <button className="rank-entry" aria-pressed={current === a} onClick={() => select(a.id)}>
            <span><b>{a.name}</b><small>{a.group || a.review?.planName || '未分组'}</small></span>
            <span>{value < 0 ? <small>{a.syncError || (a.syncedQuotaAt ? '读数已过期' : '待同步')}</small> :
              <><strong>{value}%</strong><span className="rank-track"><i style={{ width: value + '%', background: value <= 10 ? 'var(--danger)' : 'var(--accent)' }} /></span></>}</span>
            <small>{hours > 0 ? hours + ' 小时内重置' : reset ? '重置时间已过' : '重置时间未知'}<br />上次同步 {time(a.syncedQuotaAt)}</small>
            <ChevronRight size={15} />
          </button>
          <button className="icon-button" disabled={busy} title={'同步 ' + a.name} onClick={() => run('refreshQuota', { id: a.id })}><RotateCw size={15} /></button>
        </div>
      })}</div>
    </section>
    {current && <section className="surface desk-card">
      <div className="desk-line"><h2><TrendingUp size={17} /> {current.name} · 周额度剩余</h2>
        <div className="desk-actions">{[7, 30].map(n => <button key={n} className={'button sm' + (n === range ? ' primary' : '')} onClick={() => setRange(n)}>近 {n} 天</button>)}</div>
      </div>
      <div className="trend">{days.map(({ key, point }, index) => {
        const value = point ? 100 - point.used : null
        const label = key + (point ? ' 剩余 ' + value + '% · ' + time(point.at) : ' 无记录')
        return <div key={key} title={label} aria-label={label} className="trend-day">
          {point && <i style={{ height: Math.max(1, value!) + '%' }}>{range === 7 && <b>{value}%</b>}</i>}
          {(range === 7 || index % 6 === 0 || index === 29) && <small>{key.slice(5).replace('-', '/')}</small>}
        </div>
      })}</div>
      <small>{recorded.length ? '已记录 ' + recorded.length + ' 天' : '暂无历史数据'}
        {recorded.length > 1 && ' · 首末读数相差 ' + (change > 0 ? '+' : '') + change + ' 个百分点'}。每天取最后一次成功同步值，空白日期无记录。周额度重置会影响变化。</small>
    </section>}
  </>
}

export function Inbox({ data, run, busy }: { data: Snapshot; run: Run; busy: boolean }) {
  const [unread, filter] = useState(false)
  const items = data.notifications.filter(item => !unread || !item.read)
  const mark = (payload: object) => run('notifications', payload)
  return <section className="surface desk-card">
    <div className="desk-line"><div className="desk-actions">
      <button className={'button sm' + (!unread ? ' primary' : '')} onClick={() => filter(false)}>全部</button>
      <button className={'button sm' + (unread ? ' primary' : '')} onClick={() => filter(true)}>未读</button>
    </div><div className="desk-actions">
      <button className="button sm" disabled={busy || !data.notifications.some(n => !n.read)} onClick={() => mark({})}><Check size={14} />全部已读</button>
      <button className="button sm" disabled={busy || !data.notifications.some(n => n.read)} onClick={() => mark({ clearRead: true })}>清理已读</button>
    </div></div>
    {!items.length && <p className="hint">{unread ? '没有未读通知' : '暂无通知。同步异常、周额度不足和恢复时会在这里提醒。'}</p>}
    {items.map(item => <div className="desk-line inbox-row" key={item.id}>
      <Bell size={17} color={item.read ? 'var(--quiet)' : item.error ? 'var(--danger)' : 'var(--accent)'} />
      <div><b>{data.accounts.find(a => a.id === item.accountId)?.name}</b> · {item.message}<br /><small>{time(item.at)}</small></div>
      {!item.read && <button className="button sm" disabled={busy} onClick={() => mark({ id: item.id })}>标为已读</button>}
      <button className="button sm" disabled={busy} onClick={() => run('refreshQuota', { id: item.accountId })}>重新同步</button>
    </div>)}
  </section>
}

export function AccountMenu({ x, y, close, children }: { x: number; y: number; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = ref.current!
    el.style.left = Math.max(6, Math.min(x, window.innerWidth - el.offsetWidth - 10)) + 'px'
    el.style.top = Math.max(6, Math.min(y, window.innerHeight - el.offsetHeight - 10)) + 'px'
    el.querySelector('button')?.focus()
    const outside = (e: Event) => { if (!el.contains(e.target as Node)) close() }
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    window.addEventListener('pointerdown', outside)
    window.addEventListener('focusin', outside)
    window.addEventListener('keydown', escape)
    window.addEventListener('resize', close)
    return () => {
      window.removeEventListener('pointerdown', outside)
      window.removeEventListener('focusin', outside)
      window.removeEventListener('keydown', escape)
      window.removeEventListener('resize', close)
    }
  }, [x, y])
  return <div ref={ref} className="surface account-menu" onClick={close}>{children}</div>
}
