import { useRef, type FormEvent } from 'react'
import { Trash2, X } from 'lucide-react'
import type { Snapshot, Editor } from './types'
import { Modal } from './components'
import { names, languages, localInput } from './format'
import type { WorkspaceState } from './useWorkspace'
import type { AccountModel } from './accountModel'

type Props = { data: Snapshot; editor: Editor; workspace: WorkspaceState; model: AccountModel; groups: string[] }

export function EditorDialog({ data, editor, workspace, model, groups }: Props) {
  const { accountProxySearch, setAccountProxySearch, selectedProxy, setSelectedProxy, setEditor,
          setDialogError, dialogError, busy, edit, act } = workspace
  const { sources, proxies, accounts, allowSharedExit, healthy, canChooseProxy } = model
  const contextTextRef = useRef<HTMLTextAreaElement>(null)
  function submitEditor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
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

  return <Modal wide={editor.type === 'context' || editor.type === 'skill'} onClose={() => { if (!busy) setEditor(null) }}>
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
        <label className="field">无协议前缀时使用
          <select name="defaultScheme" defaultValue={editor.proxy?.scheme === 'socks5h' ? 'socks5' : 'http'}>
            <option value="http">HTTP</option><option value="socks5">SOCKS5</option>
          </select>
        </label>
        <p className="hint">支持 主机:端口:用户名:密码。地址带协议时以地址为准，留空不会更改原协议。</p>
        <label className="field">SOCKS5 域名解析
          <select name="dnsMode" defaultValue={editor.proxy?.dnsMode ?? (editor.proxy?.localDns ? 'local' : editor.proxy ? 'remote' : 'auto')}>
            <option value="auto">自动（优先代理，地址不兼容时改用本机）</option>
            <option value="remote">仅由代理解析</option><option value="local">由本机解析</option>
          </select>
        </label>
        <p className="hint">仅 SOCKS5 生效。自动回退或本机解析时，目标域名会发给本地 DNS，连接仍走代理。</p>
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
  </Modal>
}
