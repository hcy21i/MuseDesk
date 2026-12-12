import { useEffect, useState } from 'react'
import { ArrowUpRight, Code2, FileText, Github, LoaderCircle, Search, Sparkles, Star } from 'lucide-react'

export type CommunityRepo = { repo: string; description: string; stars: number; url: string }

const categories = [
  { label: '开发设计', icon: Code2 },
  { label: '文档办公', icon: FileText },
  { label: '工具', icon: Sparkles },
] as const

const featured = [
  { name: 'Frontend Design', repo: 'anthropics/skills', path: 'skills/frontend-design', category: '开发设计', description: '为网页和应用界面提供视觉设计与实现指导。' },
  { name: 'Web App Testing', repo: 'anthropics/skills', path: 'skills/webapp-testing', category: '开发设计', description: '用 Playwright 检查本地网页的交互、界面和浏览器日志。' },
  { name: 'DOCX', repo: 'anthropics/skills', path: 'skills/docx', category: '文档办公', description: '处理 Word 文档的创建、编辑和审阅。' },
  { name: 'XLSX', repo: 'anthropics/skills', path: 'skills/xlsx', category: '文档办公', description: '创建和编辑电子表格，处理公式及数据分析。' },
  { name: 'PDF', repo: 'openai/skills', path: 'skills/.curated/pdf', category: '文档办公', description: '阅读和生成 PDF，渲染页面以检查版式。' },
  { name: 'Find Skills', repo: 'vercel-labs/skills', path: 'skills/find-skills', category: '工具', description: '按任务查找可用的公开 Skill。' },
]

const stars = new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1 })

export function SkillCommunity({ favorite, loadRepos, openSource, useSkill, busy }: {
  favorite: (name: string, url: string) => React.ReactNode
  loadRepos: (keyword: string) => Promise<CommunityRepo[]>
  openSource: (url: string) => void
  useSkill: (name: string, url: string) => void
  busy: boolean
}) {
  const [draft, setDraft] = useState('')
  const [search, setSearch] = useState({ keyword: '' })
  const [category, setCategory] = useState('全部')
  const [repos, setRepos] = useState<CommunityRepo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let current = true
    setLoading(true)
    setError('')
    void loadRepos(search.keyword).then(
      result => { if (current) setRepos(result) },
      failure => { if (current) setError((failure as Error).message) },
    ).finally(() => { if (current) setLoading(false) })
    return () => { current = false }
  }, [search, loadRepos])

  const visibleSkills = featured.filter(skill =>
    (category === '全部' || skill.category === category) &&
    [skill.name, skill.repo, skill.description, skill.category].join(' ').toLowerCase().includes(search.keyword.toLowerCase()),
  )

  return <div className="skill-community">
    <form className="surface community-search" onSubmit={event => {
      event.preventDefault()
      setCategory('全部')
      setSearch({ keyword: draft.trim() })
    }}>
      <label className="search">
        <Search size={17} />
        <input aria-label="搜索社区 Skill 或仓库" placeholder="按用途、Skill 名称或仓库搜索"
          value={draft} maxLength={100} onChange={event => setDraft(event.target.value)} />
      </label>
      <button className="button primary" type="submit">搜索</button>
    </form>
    {(!search.keyword || visibleSkills.length > 0) && <section aria-labelledby="featured-skills">
      <div className="toolbar">
        <h2 id="featured-skills">精选 Skill</h2>
        {!search.keyword && <div className="filter-pills" role="group" aria-label="精选分类">
          {['全部', ...categories.map(item => item.label)].map(label =>
            <button type="button" className={category === label ? 'filter-pill active' : 'filter-pill'} key={label}
              aria-pressed={category === label} onClick={() => setCategory(label)}>{label}</button>,
          )}
        </div>}
      </div>
      <div className="skill-grid">
        {visibleSkills.map(skill => {
          const Icon = categories.find(item => item.label === skill.category)?.icon ?? Sparkles
          const url = `https://github.com/${skill.repo}/blob/main/${skill.path}/SKILL.md`
          return <article className="surface skill-card community-card" key={url}>
            <div className="community-card-heading">
              <span className="community-icon"><Icon size={19} /></span>
              <div><h3>{skill.name}</h3><small>{skill.repo}</small></div>
              <span className="pill muted">{skill.category}</span>
            </div>
            <p className="skill-preview">{skill.description}</p>
            <div className="community-card-actions">{favorite(skill.name, url)}
              <button type="button" className="button sm action" disabled={busy} aria-label={`在 Muse 中使用 ${skill.name}`}
                onClick={() => useSkill(skill.name, url)}>在 Muse 中使用</button>
              <button type="button" className="button sm" disabled={busy} aria-label={`查看 Skill ${skill.name}`}
                onClick={() => openSource(url)}>查看来源<ArrowUpRight size={14} /></button>
            </div>
          </article>
        })}
      </div>
    </section>}
    <section aria-labelledby="community-repos">
      <div className="toolbar"><h2 id="community-repos">{search.keyword ? 'GitHub 搜索结果' : 'GitHub 热门仓库'}</h2></div>
      {loading
        ? <div className="surface loading" role="status"><LoaderCircle className="spin" size={16} />正在加载 GitHub 仓库…</div>
        : error
          ? <div className="surface loading" role="status">{error}
              <button className="button sm" type="button" onClick={() => setSearch({ ...search })}>重试</button></div>
          : repos.length === 0
            ? <div className="surface loading">没有匹配的公开仓库。</div>
            : <div className="skill-grid">
                {repos.map(repo => <article className="surface skill-card community-card" key={repo.repo}>
                  <div className="community-card-heading">
                    <span className="community-icon"><Github size={19} /></span>
                    <h3 title={repo.repo}>{repo.repo}</h3>
                    <span className="pill muted" aria-label={`${repo.stars} 个 GitHub 星标`}><Star size={12} />{stars.format(repo.stars)}</span>
                  </div>
                  {repo.description && <p className="skill-preview">{repo.description}</p>}
                  <button type="button" className="button sm community-link" aria-label={`打开 GitHub 仓库 ${repo.repo}`}
                    onClick={() => openSource(repo.url)}>打开仓库<ArrowUpRight size={14} /></button>
                </article>)}
              </div>}
    </section>
  </div>
}
