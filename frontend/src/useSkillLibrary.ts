import { useEffect, useState } from 'react'
import { request } from './bridge'
import type { SkillDetail, SkillSource, Tab } from './types'
import type { WorkspaceState } from './useWorkspace'
import type { AccountModel } from './accountModel'

export function useSkillLibrary(workspace: WorkspaceState, model: AccountModel, setTab: (tab: Tab) => void) {
  const { data, edit, copyText, setBusy, setNotice, act } = workspace
  const { activeAccount, accounts } = model
  const [skillSection, setSkillSection] = useState<'community' | 'local' | 'library'>('community')
  const [skillSearch, setSkillSearch] = useState('')
  const [skillTag, setSkillTag] = useState('all')
  const [parameters, setParameters] = useState<{ source: SkillSource; fields: string[]; target?: string } | null>(null)
  const [versionInfo, setVersionInfo] = useState<{ id: string; name: string; token: string; changes: string[]; canRestore: boolean; restore: boolean } | null>(null)
  const [skillTarget, setSkillTarget] = useState<SkillSource | null>(null)
  const skills = data?.skills ?? []
  const favorites = data?.favorites ?? []
  const bookmarks = data?.bookmarks ?? []
  const files = data?.files ?? []
  const allSkillTags = [...new Set(skills.flatMap(skill => skill.tags))].sort()

  useEffect(() => {
    if (skillTag !== 'all' && !skills.some(skill => skill.tags.includes(skillTag))) {
      setSkillTag('all')
    }
  }, [skillTag, skills])
  const shownSkills = skills.filter(skill => {
    if (skillTag !== 'all' && !skill.tags.includes(skillTag)) return false
    const needle = skillSearch.trim().toLowerCase()
    if (!needle) return true
    return [skill.name, skill.description, skill.tags.join(' '), skill.entryFile, skill.id, skill.preview,
      skill.githubSource?.repo ?? '', skill.githubSource?.path ?? '']
      .join(' ').toLowerCase().includes(needle)
  })

  async function openSkillEditor(id: string) {
    setBusy('readSkill')
    setNotice(undefined)
    try {
      const detail = await request<SkillDetail>('readSkill', { id })
      edit({ type: 'skill', skill: detail })
    } catch (error) {
      setNotice({ text: (error as Error).message, error: true })
    } finally {
      setBusy('')
    }
  }

  async function copySkillBody(id: string, name: string) {
    try {
      const detail = await request<SkillDetail>('readSkill', { id })
      copyText('skill-body-' + id, detail.raw)
      setNotice({ text: `已复制 Skill「${name}」全文，可直接粘贴到 Muse 对话框。` })
    } catch (error) {
      setNotice({ text: (error as Error).message, error: true })
    }
  }

  function openWithSkill(source: SkillSource, id: string) {
    setSkillTarget(null)
    void act('useSkillInMuse', { ...source, id }, '')
  }

  async function checkSkill(id: string, name: string, restore = false) {
    setBusy('updateSkill')
    try {
      const result = await request<{ token: string; changes: string[]; canRestore: boolean }>('updateSkill', { id, restore })
      setVersionInfo({ ...result, id, name, restore })
    } catch (error) { setNotice({ text: (error as Error).message, error: true }) }
    finally { setBusy('') }
  }

  async function useSkill(source: SkillSource, target?: string) {
    setBusy('skillTemplate')
    try {
      const { fields, template } = await request<{ fields: string[]; template: string }>('skillTemplate', source)
      source = { ...source, template }
      if (fields.length) {
        if (activeAccount) await act('leaveEmbedded', {}, '')
        setParameters({ source, fields, target })
        return
      }
      if (target) openWithSkill(source, target)
      else chooseSkillAccount(source)
    } catch (error) { setNotice({ text: (error as Error).message, error: true }) }
    finally { setBusy(current => current === 'skillTemplate' ? '' : current) }
  }
  function chooseSkillAccount(source: SkillSource) {
    if (accounts.length === 1) openWithSkill(source, accounts[0].id)
    else if (accounts.length > 1) setSkillTarget(source)
    else {
      setTab('accounts')
      setNotice({ text: '先添加一个 Muse 账号，再在对话中使用 Skill。' })
    }
  }

  return {
    skills, favorites, bookmarks, files, skillSection, setSkillSection, skillSearch, setSkillSearch,
    skillTag, setSkillTag, allSkillTags, shownSkills, parameters, setParameters, versionInfo, setVersionInfo,
    skillTarget, setSkillTarget, openSkillEditor, copySkillBody, checkSkill, useSkill, openWithSkill,
    chooseSkillAccount,
  }
}

export type SkillLibrary = ReturnType<typeof useSkillLibrary>
