import { useEffect, useRef, useState } from 'react'
import { Monitor } from 'lucide-react'
import { request } from './bridge'
import { Maintenance } from './management'
import { Modes } from './windows'
import type { Kind, Snapshot, Tab } from './types'
import { names, formatBytes } from './format'
import type { WorkspaceState } from './useWorkspace'
import type { Updates } from './useUpdates'

type Props = {
  data: Snapshot
  workspace: WorkspaceState
  updates: Updates
  setting: string
  setSetting: (setting: string) => void
  setTab: (tab: Tab) => void
}

export function SettingsPage({ data, workspace, updates, setting, setSetting, setTab }: Props) {
  const { setNotice, setBusy, busy, commitSnapshot, edit, updateUi, act } = workspace
  const { release, updateMessage, updating, prepared, checkVersion, installVersion } = updates
  const [network, setNetwork] = useState<{ tun: boolean; interface: string }>()
  const browserForm = useRef<HTMLFormElement>(null)
  useEffect(() => {
    if (setting !== '浏览器与网络') return
    let active = true
    let timer: number
    async function refresh() {
      try {
        if (document.hidden) return
        const result = await request<NonNullable<typeof network>>('outboundNetwork')
        if (active) setNetwork(result)
      } catch {
        // A failed sample leaves the last known interface visible.
      } finally {
        if (active) timer = window.setTimeout(refresh, 15000)
      }
    }
    void refresh()
    return () => { active = false; window.clearTimeout(timer) }
  }, [setting])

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

  return <>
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
  </>
}
