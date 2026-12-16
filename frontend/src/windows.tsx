import { useEffect, useState } from 'react'
import { LayoutGrid, PanelBottomClose, Pin, ExternalLink, Monitor, RotateCcw, Focus, Cpu, MemoryStick } from 'lucide-react'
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
  const [selection, select] = useState<string[]>(() => data.accounts.filter(a => a.floating).map(a => a.id))
  const [combined, combine] = useState(true)
  const [perRow, setPerRow] = useState(0)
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
  const columns = perRow <= ids.length ? perRow : 0
  const split = ids.length === 3 && !columns
  const cols = columns || Math.ceil(Math.sqrt(ids.length)) || 1
  const layout = ['自动排列','单窗口','左右分屏','左一右二','四宫格'][ids.length] || '自动排列'
  const size = data.ui?.windowSize ?? 'standard'
  const arrange = () => run('arrange', { ids, combined, screen: display?.id, columns: columns || undefined })
  const floating = data.accounts.filter(a=>a.floating).length
  const all = ids.length === data.accounts.length
  const clear = () => { select([]); setPerRow(0) }
  return <>
    <section className="surface win-manager">
      <div className="desk-line win-heading">
        <h2>窗口排列</h2>
        <label className="win-screen"><Monitor size={15}/>
          <select className="compact-select" aria-label="目标显示器" value={display?.id ?? ''} onChange={e=>pick(e.target.value)}>
            {stats?.screens.map((s,i)=><option key={s.id} value={s.id}>{s.primary?'主显示器':'显示器 '+(i+1)} · {s.area[2]} × {s.area[3]}</option>)}
          </select>
        </label>
      </div>
      <div className="win-tools">
        <label className="win-layout" title="按勾选顺序排列，默认根据账号数量选择布局">
          {ids.length && ids.length<=12 ? <span className="win-grid" aria-hidden="true" style={{gridTemplateColumns:'repeat('+cols+',1fr)'}}>
            {ids.map((id,i)=><i key={id} style={{gridRow:split && !i?'span 2':undefined}} />)}
          </span> : <LayoutGrid size={16}/>}
          <select className="compact-select" aria-label="排列方式" value={columns} disabled={busy || ids.length<2}
            onChange={e=>setPerRow(Number(e.target.value))}>
            <option value={0}>{layout}</option>
            {ids.map((id,i)=><option key={id} value={i+1}>{ids.length===3 && i===2?'三列并排':'每行 '+(i+1)+' 个'}</option>)}
          </select>
        </label>
        <div className="win-size" role="group" aria-label="窗口尺寸" title="用于首次独立打开和应用排列">
          {([['compact','小巧'],['standard','标准'],['wide','宽松']] as const).map(([key,label])=>
            <button key={key} aria-pressed={size===key} disabled={busy}
              onClick={()=>run('saveUi',{windowSize:key})}>{label}</button>)}
        </div>
        {ids.length>1 && <label className="win-combine"><input type="checkbox" disabled={busy} checked={combined}
          onChange={e=>combine(e.target.checked)}/>合并窗口</label>}
        <button className="button primary" disabled={busy || !ids.length || !display} onClick={arrange}>
          应用排列{ids.length ? ' ('+ids.length+')' : ''}</button>
      </div>
      {error && <small role="alert">{error}</small>}
      <div className="win-bulk desk-line">
        <div className="desk-actions">
          <label><input type="checkbox" disabled={busy || !data.accounts.length} checked={all && !!ids.length}
            ref={el=>{if(el) el.indeterminate=!!ids.length && !all}}
            onChange={()=>all?clear():select(data.accounts.map(a=>a.id))}/>全选</label>
          {ids.length>0 && !all && <button disabled={busy} onClick={clear}>清空</button>}
        </div>
        <div className="desk-actions">
          {floating>0 && <button disabled={busy} title="本次运行保留网页与草稿，会继续占用内存"
            onClick={()=>run('collectWindows',{})}><PanelBottomClose size={15}/>全部收回</button>}
          {previous.length>0 && <button disabled={busy} title={'仅恢复窗口，不恢复草稿。'+previous.map(a=>a.name).join('、')}
            onClick={()=>run('arrange',{restore:true})}><RotateCcw size={14}/>恢复上次窗口</button>}
        </div>
      </div>
      {!data.accounts.length && <p className="hint">请先在工作台添加账号。</p>}
      {data.accounts.map(a=>{
        const index=ids.indexOf(a.id)
        const pinned=stats?.pinned.includes(a.id)
        return <div className="win-row" key={a.id}>
          <label title={a.name}>
            <input type="checkbox" checked={index>=0} disabled={busy}
              onChange={e=>select(e.target.checked?[...ids,a.id]:ids.filter(id=>id!==a.id))}/>
            <span className="win-name">{a.avatar && a.avatar+' '}{a.name}</span>
            {index>=0 && <b title="排列顺序">{index+1}</b>}
            {a.group && <small className="win-group">{a.group}</small>}
          </label>
          <small className={'win-state'+(a.floating?' live':'')}>{a.combined?'组合窗口':a.floating?'独立窗口':a.suspended?'已休眠':a.embedded?'后台页面':'未打开'}</small>
          <div className="desk-actions">
            {a.floating && <>
              <button disabled={busy || !stats} aria-pressed={!!pinned} title={(pinned?'取消置顶':'置顶窗口')+(a.combined?'（整组）':'')}
                aria-label={pinned?'取消置顶':'置顶窗口'} onClick={()=>run('pinWindow',{id:a.id,enabled:!pinned})}><Pin size={15}/></button>
              <button disabled={busy} onClick={()=>run('openEmbedded',{id:a.id})}>收回</button>
            </>}
            <button disabled={busy} onClick={()=>run('detach',{id:a.id})}>
              {a.floating?<><Focus size={15}/>定位窗口</>:<><ExternalLink size={15}/>独立打开</>}</button>
          </div>
        </div>
      })}
    </section>
    <div className="win-stats" title="每 3 秒更新，工作集可能重复统计共享内存">
      <span><MemoryStick size={15}/>内存 {stats?Math.round(stats.memory/1048576)+' MB':'—'}</span>
      <span><Cpu size={15}/>CPU {stats?.cpu==null?'—':stats.cpu+'%'}</span>
      <span>已弹出 {floating} 个账号</span><span>已休眠 {data.accounts.filter(a=>a.suspended).length}</span>
      <span>进程 {stats?.processes ?? '—'}</span>
    </div>
    <Modes mode={data.ui?.performanceMode ?? 'balanced'} busy={busy} change={change} />
    <button className="button" disabled={busy || !data.accounts.some(a => a.embedded && !a.floating)} onClick={() => run('sleepOtherAccounts', {})}>休眠空闲后台页面</button>
  </>
}
