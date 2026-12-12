import { useEffect, useState } from 'react'
import { Columns2, LayoutGrid, Pin, PanelsTopLeft } from 'lucide-react'
import type { Snapshot } from './main'
import { request } from './bridge'

const modes = [
  ['eco', '节能', '尽快释放空闲后台页面，切回时可能重新加载。'],
  ['balanced', '均衡', '保留最近 1 个后台页面，闲置 30 秒尝试休眠，90 秒后释放。'],
  ['performance', '性能', '保留最近 5 个后台页面，闲置 3 分钟尝试休眠，15 分钟后释放。'],
] as const
export type Mode = typeof modes[number][0]
type Stats = {
  memory: number; cpu: number | null; processes: number; previous: string[]; pinned: string[]
  screens: { id: string; area: number[]; primary: boolean }[]
}

export function Modes({ mode, change, busy }: { mode: Mode; change: (mode: Mode) => void; busy: boolean }) {
  return <section className="surface desk-card settings">
    <h2>性能模式</h2>
    <div className="desk-actions">{modes.map(([id, label]) => <button key={id} disabled={busy}
      aria-pressed={mode === id} className={'button' + (mode === id ? ' primary' : '')}
      onClick={() => change(id)}>{label}</button>)}</div>
    <small>{modes.find(m => m[0] === mode)?.[2]}独立窗口、检测中的页面和已检测到草稿或生成任务的页面不参与自动回收。</small>
  </section>
}

export function Windows({ data, busy, run, change }: { data: Snapshot; busy: boolean
  run: (command: string, payload: object) => void; change: (mode: Mode) => void }) {
  const [stats, update] = useState<Stats>()
  const [error, warn] = useState('')
  const [screen, pick] = useState('')
  const [selection, select] = useState<string[]>(() => data.accounts.filter(a => a.floating).map(a => a.id).slice(0, 4))
  useEffect(() => {
    if (busy) return
    let stopped = false
    let timer = 0
    async function read() {
      try {
        if (!document.hidden) {
          const next = await request<Stats>('resources')
          if (!stopped) { update(next); warn('') }
        }
      } catch (e) { if (!stopped) warn((e as Error).message) }
      finally { if (!stopped) timer = window.setTimeout(read, 3000) }
    }
    void read()
    return () => { stopped = true; clearTimeout(timer) }
  }, [busy])
  const ids = selection.filter(id => data.accounts.some(a => a.id === id))
  const previous = data.accounts.filter(a => stats?.previous.includes(a.id))
  const display = stats?.screens.find(s => s.id === screen) ?? stats?.screens[0]
  const arrange = () => run('arrange', { ids, screen: display?.id })
  return <>
    <div className="metrics">
      <div><span>进程总内存</span><b>{stats ? Math.round(stats.memory / 1048576) + ' MB' : '—'}</b></div>
      <div><span>CPU 占用</span><b>{stats?.cpu == null ? '采样中' : stats.cpu + '%'}</b></div>
      <div><span>独立窗口</span><b>{data.accounts.filter(a => a.floating).length}</b></div>
      <div><span>已休眠</span><b>{data.accounts.filter(a => a.suspended).length}</b></div>
    </div>
    <section className="surface desk-card">
      <div className="desk-line"><h2>窗口排列</h2>
        <select className="compact-select" aria-label="目标显示器" value={display?.id ?? ''} onChange={e => pick(e.target.value)}>
          {stats?.screens.map((s, i) => <option key={s.id} value={s.id}>{s.primary ? '主显示器' : '显示器 ' + (i + 1)} · {s.area[2]} × {s.area[3]}</option>)}
        </select>
      </div>
      <small>按勾选顺序从左到右、从上到下排列。未打开的账号会先检查网络出口。拖动或调整窗口大小后自动记忆位置。</small>
      {error && <small role="alert">{error}</small>}
      <div className="desk-actions">
        <button className="button primary" disabled={busy || ids.length !== 2 || !display} onClick={arrange}><Columns2 size={16} />左右分屏</button>
        <button className="button primary" disabled={busy || ids.length !== 4 || !display} onClick={arrange}><LayoutGrid size={16} />四宫格</button>
        <button className="button" disabled={busy || !previous.length} title={previous.map(a => a.name).join('、')}
          onClick={() => run('arrange', { restore: true })}>恢复上次窗口 ({previous.length})</button>
        <button className="button" disabled={busy || !ids.length} onClick={() => select([])}>清空选择 ({ids.length})</button>
      </div>
      {!data.accounts.length && <small>请先在工作台添加账号。</small>}
      {data.accounts.map(a => {
        const index = ids.indexOf(a.id)
        const pinned = stats?.pinned.includes(a.id)
        return <div className="desk-line window-account" key={a.id}>
          <label><input type="checkbox" checked={index >= 0} disabled={busy || index < 0 && ids.length === 4}
            onChange={e => select(e.target.checked ? [...ids, a.id] : ids.filter(id => id !== a.id))} />
            {index >= 0 && <b>{index + 1} · </b>}{a.name}</label>
          <small>{a.floating ? '独立窗口' : a.suspended ? '已休眠' : a.embedded ? '后台页面' : '未打开'}</small>
          <div className="desk-actions">
            {a.floating && <>
              <button className={'button sm' + (pinned ? ' primary' : '')} disabled={busy || !stats} aria-pressed={!!pinned}
                onClick={() => run('pinWindow', { id: a.id, enabled: !pinned })}><Pin size={14} />{pinned ? '取消置顶' : '窗口置顶'}</button>
              <button className="button sm" disabled={busy} onClick={() => run('openEmbedded', { id: a.id })}>收回工作台</button>
            </>}
            <button className="button sm" disabled={busy} onClick={() => run('detach', { id: a.id })}>
              <PanelsTopLeft size={14} />{a.floating ? '定位窗口' : '独立打开'}</button>
          </div>
        </div>
      })}
      <small>每 3 秒采样 Muse Desk 及其子进程（当前 {stats?.processes ?? '—'} 个），内存按工作集相加，可能重复统计共享页。恢复会重新打开上次退出时的独立窗口和主窗口账号，不恢复未发送的内容。</small>
    </section>
    <Modes mode={data.ui?.performanceMode ?? 'balanced'} busy={busy} change={change} />
    <button className="button" disabled={busy || !data.accounts.some(a => a.embedded && !a.floating)} onClick={() => run('sleepOtherAccounts', {})}>休眠空闲后台页面</button>
  </>
}
