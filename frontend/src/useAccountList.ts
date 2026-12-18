import { useEffect, useRef, useState } from 'react'
import type { AccountFilter, AccountSort, Account, Tab } from './types'
import { names } from './format'
import type { WorkspaceState } from './useWorkspace'
import type { AccountModel } from './accountModel'

export function useAccountList(tab: Tab, model: AccountModel, workspace: WorkspaceState) {
  const { accounts, accountMeta, freshIds } = model
  const { busy, run } = workspace
  const [batch, setBatch] = useState(false)
  const [selected, select] = useState<string[]>([])
  const [groupName, setGroupName] = useState('')
  const [menu, setMenu] = useState<{ id: string; x: number; y: number }>()
  const drag = useRef('')
  const [dropId, setDropId] = useState('')
  useEffect(() => {
    setMenu(undefined)
    setBatch(false)
    select([])
    window.scrollTo(0, 0)
  }, [tab])
  const [search, setSearch] = useState('')
  const [accountFilter, setAccountFilter] = useState<AccountFilter>('all')
  const [accountSort, setAccountSort] = useState<AccountSort>('default')
  const [accountGroup, setAccountGroup] = useState('')
  const accountFilterCounts: Record<AccountFilter, number> = {
    all: accounts.length,
    active: accounts.filter(account => accountMeta.get(account.id)?.isActive).length,
    stopped: accounts.filter(account => !accountMeta.get(account.id)?.isActive).length,
    attention: accounts.filter(account => accountMeta.get(account.id)?.needsAttention).length,
  }
  const searchTerm = search.trim().toLowerCase()
  const groups = [...new Set(accounts.flatMap(account => account.group ? [account.group] : []))].sort()
  const shownAccounts = accounts.filter(account => {
    const meta = accountMeta.get(account.id)!
    const hay = [account.name, account.note, account.group, names[account.browser], meta.proxy?.name, meta.effectiveIp].join(' ').toLowerCase()
    if (accountGroup && account.group !== accountGroup) return false
    if (!hay.includes(searchTerm)) return false
    if (accountFilter === 'active') return meta.isActive
    if (accountFilter === 'stopped') return !meta.isActive
    if (accountFilter === 'attention') return meta.needsAttention
    return true
  })
  if (accountSort === 'active') {
    const rank = (account: Account) => account.embedded && !account.suspended ? 0 : account.running || account.embedded ? 1 : 2
    shownAccounts.sort((a, b) => rank(a) - rank(b))
  } else if (accountSort === 'quota') {
    const order = (a: Account) => freshIds.has(a.id) ? a.review?.quotaUsed ?? 999 : 999
    shownAccounts.sort((a, b) => order(a) - order(b))
  }
  if (accountSort !== 'default') {
    shownAccounts.sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned))
  }

  const chosen = shownAccounts.filter(a => selected.includes(a.id)).map(a => a.id)
  const menuAccount = accounts.find(a => a.id === menu?.id)
  const manual = accountSort === 'default' && !busy && !batch
  function moveAccount(id: string, target: string) {
    if (manual && id && target && id !== target) run('editAccounts', { action: 'move', ids: [id], target })
  }
  return {
    batch, setBatch, selected, select, groupName, setGroupName, menu, setMenu, drag, dropId, setDropId,
    search, setSearch, accountFilter, setAccountFilter, accountSort, setAccountSort, accountGroup, setAccountGroup,
    accountFilterCounts, groups, shownAccounts, chosen, menuAccount, manual, moveAccount,
  }
}

export type AccountList = ReturnType<typeof useAccountList>
