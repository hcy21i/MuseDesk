import { useEffect, useState, type ReactNode } from 'react'
import { FolderPlus, LockKeyhole, Plus, PanelsTopLeft } from 'lucide-react'
import type { Snapshot } from './main'
import { request } from './bridge'

export type Project = { id: string; name: string; notes: string; accounts: string[]; skills: string[]; files: string[] }
type Props = { data: Snapshot; commit: (data: Snapshot) => void; busy: boolean }
type Report = { issues: string[]; broken: number; fixed: number }
type StorageInfo = { sizes: Record<string, number>; archives: string[] }

export function Gate({ children }: { children: (lock: () => void) => ReactNode }) {
  const [locked, setLocked] = useState<boolean>()
  const [error, setError] = useState('')
  function check() {
    if (window.pywebview) request<boolean>('lockStatus').then(setLocked, e => setError(e.message))
  }
  useEffect(() => {
    check()
    window.addEventListener('pywebviewready', check)
    return () => window.removeEventListener('pywebviewready', check)
  }, [])
  if (locked === false) return children(() => { setError(''); setLocked(true) })
  return <main className="desk-gate">
    <form className="surface desk-card" onSubmit={e => {
      e.preventDefault()
      const pin = new FormData(e.currentTarget).get('pin')
      request<boolean>('unlock', { pin }).then(setLocked, e => setError(e.message))
    }}>
      <LockKeyhole size={28} />
      <h2>Muse Desk · {locked ? '工作台已锁定' : '正在连接工作台'}</h2>
      {locked && <><label className="field">工作台密码<input autoFocus required name="pin" type="password" /></label>
        <button className="button primary">解锁</button></>}
      {error && <small role="alert">{error}</small>}
    </form>
  </main>
}

export function Projects({ data, commit, busy, run, use, selected, select }: Props & {
  selected: string; select: (id: string) => void
  run: (command: string, payload: object) => void
  use: (skill: NonNullable<Snapshot['skills']>[number]) => void
}) {
  const [draft, edit] = useState<Project>()
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const projects = data.projects
  const current = projects.find(p => p.id === selected) ?? projects[0]
  async function save(payload: object) {
    setSaving(true)
    setError('')
    try {
      const next = await request<Snapshot>('project', payload)
      commit(next)
      select(draft?.id || next.projects.at(-1)?.id || '')
      edit(undefined)
    } catch (e) { setError((e as Error).message) }
    finally { setSaving(false) }
  }
  const create = () => { setError(''); edit({ id: '', name: '', notes: '', accounts: [], skills: [], files: [] }) }
  if (draft) return <form className="surface desk-card" onSubmit={e => { e.preventDefault(); void save(draft) }}>
    <h2>{draft.id ? '编辑项目' : '新建项目'}</h2>
    <label className="field">项目名称<input autoFocus required maxLength={60} value={draft.name}
      onChange={e => edit({ ...draft, name: e.target.value })} /></label>
    <label className="field">工作记录<textarea rows={4} placeholder="目标、进度或下次继续的事项" value={draft.notes}
      onChange={e => edit({ ...draft, notes: e.target.value })} /></label>
    {(['accounts', 'skills', 'files'] as const).map(key => <fieldset key={key}>
      <legend>{{ accounts: '关联账号', files: '常用文件', skills: '本地 Skill' }[key]}</legend>
      {!data[key]?.length && <small>{key === 'accounts' ? '可稍后在工作台添加账号。' : '可稍后在 Skill 社区添加资源。'}</small>}
      <div className="desk-actions">{data[key]?.map(item => <label key={item.id}>
        <input type="checkbox" checked={draft[key].includes(item.id)} onChange={e => edit({ ...draft,
          [key]: e.target.checked ? [...draft[key], item.id] : draft[key].filter(id => id !== item.id) })} /> {item.name}
      </label>)}</div>
    </fieldset>)}
    {error && <small role="alert">{error}</small>}
    <div className="desk-actions"><button disabled={busy || saving} className="button primary">保存项目</button>
      <button className="button" type="button" disabled={saving} onClick={() => { edit(undefined); setError('') }}>取消</button></div>
  </form>
  return <>
    <div className="desk-actions project-tabs">
      {projects.map(p => <button key={p.id} className={'button' + (current === p ? ' primary' : '')}
        onClick={() => select(p.id)}>{p.name}</button>)}
      <button className="button" onClick={create}><Plus size={16} />新建项目</button>
    </div>
    {!current ? <section className="surface desk-card"><FolderPlus size={26} />
      <h2>为第一项任务创建空间</h2><small>写下目标，选择参与的账号和本地素材。删除项目会保留原始资源。</small></section>
    : <section className="surface desk-card">
      <div className="desk-line"><h2>{current.name}</h2><div className="desk-actions">
        <button className="button sm" disabled={saving} onClick={() => edit(current)}>编辑项目</button>
        <button className="button sm" disabled={saving || busy} onClick={() => {
          if (window.confirm('删除项目「' + current.name + '」及工作记录？账号和素材将保留。')) void save({ id: current.id, delete: true })
        }}>删除</button></div></div>
      {error && <small role="alert">{error}</small>}
      <p className="project-notes">{current.notes || '暂无工作记录，可在编辑项目时添加。'}</p>
      <h3>项目账号 · {current.accounts.length}</h3>
      {data.accounts.filter(a => current.accounts.includes(a.id)).map(a => <div key={a.id} className="desk-line">
        <b>{a.name}</b><div className="desk-actions">
          {a.floating && <button disabled={busy} className="button sm" onClick={() => run('detach', { id: a.id })}><PanelsTopLeft size={14} />定位窗口</button>}
          <button disabled={busy} className="button sm" onClick={() => run('openEmbedded', { id: a.id })}>{a.floating ? '收回工作台' : '打开 Muse'}</button>
        </div></div>)}
      <h3>账号收藏的对话</h3>
      <div className="desk-actions">{data.bookmarks?.filter(b => current.accounts.includes(b.accountId)).map(b =>
        <button disabled={busy} key={b.id} className="button sm" onClick={() => run('openBookmark', { id: b.id })}>{b.title}</button>)}</div>
      <h3>项目素材</h3>
      <div className="desk-actions">
        {data.skills?.filter(s => current.skills.includes(s.id)).map(s =>
          <button disabled={busy} className="button sm" key={s.id} onClick={() => use(s)}>使用 · {s.name}</button>)}
        {data.files?.filter(f => current.files.includes(f.id)).map(f =>
          <button disabled={busy} className="button sm" key={f.id} onClick={() => run('library', { action: 'copyFile', id: f.id })}>复制 · {f.name}</button>)}
      </div>
    </section>}
  </>
}

const labels: Record<string, string> = { profiles: '账号环境', 'profile-backups': '环境存档', skills: '本地 Skill', 'skill-history': '历史版本', backups: '配置备份' }
export function Maintenance({ data, commit, formatBytes, busy, guide }: Props & { formatBytes: (n: number) => string; guide: () => void }) {
  const [report, setReport] = useState<Report>()
  const [storage, setStorage] = useState<StorageInfo>()
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState(false)
  async function perform(action: () => Promise<void>) {
    setPending(true)
    setMessage('')
    try { await action() } catch (e) { setMessage((e as Error).message) }
    finally { setPending(false) }
  }
  async function diagnose(repair = false) {
    const result = await request<Report>('diagnose', { repair })
    setReport(result)
    if (repair) commit(await request<Snapshot>('snapshot'))
  }
  async function scan() { setStorage(await request<StorageInfo>('storage')) }
  return <section className="surface settings desk-card">
    <div className="desk-line"><h2>工作台管理</h2><button className="button sm" onClick={guide}>重看新手引导</button></div>
    <fieldset disabled={busy || pending}>
      <legend>数据与诊断</legend>
      <small>当前工作区 · {data.dataPath}</small>
      <div className="desk-actions">
        <button className="button" onClick={() => perform(async () => { await request('openDataDir') })}>打开工作区</button>
        <button className="button" onClick={() => {
          if (window.confirm('副本含浏览器登录数据、账号和本地 Skill，未额外加密。请选择受信任的本地文件夹。外部素材仅保留原路径，运行日志不复制。'))
            void perform(async () => setMessage(await request<string>('copyWorkspace')))
        }}>复制完整工作区</button>
        <button className="button" onClick={() => perform(async () => { await request('openLog') })}>查看运行日志</button>
      </div>
      <div className="desk-actions">
        <button className="button" onClick={() => perform(scan)}>查看存储占用</button>
        <button className="button" onClick={() => perform(async () => { setMessage(await request<string>('localBackup')); await scan() })}>本地备份配置</button>
        <button className="button" onClick={() => perform(() => diagnose())}>运行诊断</button>
      </div>
      {storage && <>
        <div className="desk-actions sizes">{Object.entries(storage.sizes).map(([k, v]) => <span key={k}>{labels[k]}<b>{formatBytes(v)}</b></span>)}</div>
        {storage.archives.map(name => {
          const account = data.accounts.find(a => a.id === name.slice(0, -23))
          return <div className="desk-line" key={name}>{account?.name || '未知账号'} · {name.slice(-22, -7)}
            <button className="button sm" disabled={!account || account.running || account.embedded} onClick={() => {
              if (window.confirm('恢复该账号环境？当前环境将先归档，登录状态可能变化。')) void perform(async () => {
                setMessage(await request<string>('restoreArchive', { id: account?.id, name })); await scan()
              })
            }}>恢复存档</button></div>
        })}
      </>}
      {report && <div className="desk-report">
        <b>{report.issues.length + report.broken ? '发现以下问题' : '本地检查通过'}</b>
        {report.issues.map((issue, i) => <p key={i}>{issue}</p>)}
        {!!report.fixed && <p>已备份配置并移除 {report.fixed} 条失效引用。</p>}
        {!!report.broken && <button className="button" onClick={() => {
          if (window.confirm('移除不可访问的文件快捷方式、失效收藏和项目引用？请先确认外接磁盘已连接。原文件不会删除。')) void perform(() => diagnose(true))
        }}>备份并修复 {report.broken} 条失效引用</button>}
      </div>}
    </fieldset>
    <form onSubmit={e => {
      e.preventDefault()
      const form = e.currentTarget
      const values = new FormData(form)
      const remove = (e.nativeEvent as SubmitEvent).submitter?.id === 'remove-password'
      const pin = remove ? '' : values.get('pin')
      if (!remove && (!pin || pin !== values.get('repeat'))) return setMessage('请两次输入相同的新密码。')
      void perform(async () => {
        commit(await request<Snapshot>('setPassword', { pin, old: values.get('old') || '' }))
        form.reset()
        setMessage(remove ? '已关闭工作台锁。' : '密码已保存，可在侧栏锁定。下次启动需要解锁。')
      })
    }}>
      <fieldset disabled={busy || pending}><legend>工作台锁</legend>
        <small>锁定时隐藏内嵌页面和独立窗口。外部浏览器与本地文件仍可访问。请妥善保管密码。</small>
        <div className="desk-actions">
          {data.hasPassword && <label className="field">当前密码<input type="password" name="old" required /></label>}
          <label className="field">新密码<input type="password" name="pin" placeholder="至少 6 位" /></label>
          <label className="field">确认密码<input type="password" name="repeat" /></label>
        </div>
        <div className="desk-actions"><button className="button">{data.hasPassword ? '修改密码' : '启用密码'}</button>
          {data.hasPassword && <button className="button" id="remove-password">关闭工作台锁</button>}</div>
      </fieldset>
    </form>
    <small role="status">{pending ? '处理中…' : message}</small>
  </section>
}
