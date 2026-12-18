import { Star, Check, Copy, Download, FolderOpen, Github, LoaderCircle, Pencil, Search, Sparkles, Trash2 } from 'lucide-react'
import { SkillCommunity, type CommunityRepo } from './skill-community'
import { request } from './bridge'
import type { SkillSource, Account } from './types'
import { Empty } from './components'
import { formatBytes, formatDate } from './format'
import type { WorkspaceState } from './useWorkspace'
import type { SkillLibrary } from './useSkillLibrary'

function loadCommunityRepos(keyword: string) {
  return request<CommunityRepo[]>('findCommunityRepos', { keyword })
}

type Props = { workspace: WorkspaceState; library: SkillLibrary; accounts: Account[] }

export function SkillsPage({ workspace, library, accounts }: Props) {
  const { busy, copiedKey, edit, copyText, act } = workspace
  const { skills, favorites, bookmarks, files, skillSection, setSkillSection, skillSearch, setSkillSearch,
          skillTag, setSkillTag, allSkillTags, shownSkills, openSkillEditor, copySkillBody, checkSkill, useSkill } = library
  function favoriteButton(source: SkillSource) {
    const saved = favorites.some(f => 'skillId' in f ? 'skillId' in source && source.skillId === f.skillId : 'url' in source && source.url === f.url)
    return <button className="button sm" type="button" aria-pressed={saved} disabled={!!busy}
      onClick={() => void act('library', { action: 'favorite', source }, '')}>
      <Star size={14} fill={saved ? 'currentColor' : 'none'} />{saved ? '已收藏' : '收藏'}</button>
  }

  return <>
    <nav className="skill-sections" aria-label="Skill 页面">
      <button type="button" className={skillSection === 'community' ? 'button active' : 'button'}
        aria-pressed={skillSection === 'community'} onClick={() => setSkillSection('community')}><Sparkles size={16} />社区发现</button>
      <button type="button" className={skillSection === 'local' ? 'button active' : 'button'}
        aria-pressed={skillSection === 'local'} onClick={() => setSkillSection('local')}><FolderOpen size={16} />我的仓库</button>
      <button type="button" className={skillSection === 'library' ? 'button active' : 'button'}
        onClick={() => setSkillSection('library')}><Star size={16} />我的收藏 · 常用文件</button>
    </nav>
    {skillSection === 'library' && <div className="library-grid">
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
    {skillSection === 'community' &&
      <SkillCommunity favorite={(name, url) => favoriteButton({ name, url })} loadRepos={loadCommunityRepos} openSource={url => void act('openCommunitySource', { url }, '')}
        useSkill={(name, url) => useSkill({ name, url })} busy={!!busy} />}
    {skillSection === 'local' && <>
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
  </>
}
