import type { Account, Proxy, Snapshot } from './types'
import { reviewDue } from './format'

export function accountModel(data: Snapshot | null, now: number) {
  const sources = data?.clash.sources ?? []
  const proxies = data?.proxies ?? []
  const accounts = [...(data?.accounts ?? [])].sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned))
  const exitCounts = new Map<string, number>()
  const exitGroups = new Map<string, Proxy[]>()
  for (const proxy of proxies) {
    if (proxy.exitIp && !proxy.unavailable) {
      exitCounts.set(proxy.exitIp, (exitCounts.get(proxy.exitIp) ?? 0) + 1)
      if (!proxy.exitError) {
        const list = exitGroups.get(proxy.exitIp) ?? []
        list.push(proxy)
        exitGroups.set(proxy.exitIp, list)
      }
    }
  }
  const proxyById = new Map(proxies.map(p => [p.id, p]))
  const accountEffectiveIp = new Map<string, string>()
  const accountIpCounts = new Map<string, number>()
  for (const account of accounts) {
    const proxy = account.proxyId ? proxyById.get(account.proxyId) : undefined
    const historical = proxy && !proxy.exitError && !proxy.unavailable ? proxy.exitIp : null
    const effective = account.launchExitIp || historical || null
    if (effective) {
      accountEffectiveIp.set(account.id, effective)
      accountIpCounts.set(effective, (accountIpCounts.get(effective) ?? 0) + 1)
    }
  }
  const accountMeta = new Map<string, {
    proxy: Proxy | undefined
    effectiveIp: string | null
    ipConflict: boolean
    drifted: boolean
    isActive: boolean
    needsAttention: boolean
    statePill: { label: string; tone: 'online' | 'warn' | 'muted' }
  }>()
  const allowSharedExit = !!data?.allowSharedExit
  for (const account of accounts) {
    const proxy = account.proxyId ? proxyById.get(account.proxyId) : undefined
    const effectiveIp = accountEffectiveIp.get(account.id) ?? null
    const ipConflict = !!effectiveIp && (accountIpCounts.get(effectiveIp) ?? 0) > 1
    const drifted = !!(account.launchExitIp && proxy?.exitIp && !proxy.exitError && !proxy.unavailable
      && account.launchExitIp !== proxy.exitIp)
    const isActive = !!(account.embedded || account.running)
    const lowQuota = account.syncedQuotaAt && now - Date.parse(account.syncedQuotaAt) < 3600000 && (account.review?.quotaUsed ?? 0) >= 90
    const needsAttention = !!lowQuota || !!account.syncError || drifted || !!proxy?.exitError || proxy?.museCheck?.ok === false || account.review?.sessionState === 'needsLogin' || reviewDue(account.review, now)
      || !!proxy?.unavailable || (!allowSharedExit && ipConflict)
    const statePill = account.embedded
      ? (account.suspended ? { label: '内嵌休眠', tone: 'warn' as const } : { label: '内嵌运行', tone: 'online' as const })
      : account.running
        ? { label: '外部运行', tone: 'online' as const }
        : { label: '已关闭', tone: 'muted' as const }
    accountMeta.set(account.id, { proxy, effectiveIp, ipConflict, drifted, isActive, needsAttention, statePill })
  }

  let duplicateCleanCount = 0
  for (const group of exitGroups.values()) {
    if (group.length < 2) continue
    const unboundCount = group.filter(item => !item.assignedTo).length
    duplicateCleanCount += unboundCount === group.length ? group.length - 1 : unboundCount
  }
  const healthy = (proxy: Proxy) => !!proxy.exitIp && !proxy.exitError && !proxy.unavailable
  const canChooseProxy = (proxy: Proxy, account?: Account) => {
    if (proxy.id === account?.proxyId) return true
    if (proxy.unavailable) return false
    if (allowSharedExit) return true
    const ip = !proxy.exitError ? proxy.exitIp : null
    const ownExit = account && accountEffectiveIp.get(account.id)
    return !proxy.assignedTo && (!ip || (accountIpCounts.get(ip) ?? 0) <= Number(ip === ownExit))
  }
  const failed = (proxy: Proxy) => !!proxy.exitError || !!proxy.unavailable
  const failedProxyCount = proxies.filter(failed).length
  const ready = (p: Proxy) => healthy(p) && p.museCheck?.ok !== false
  const unusedExit = (p: Proxy) => ready(p) && !p.assignedTo && !accountIpCounts.has(p.exitIp!) &&
    !exitGroups.get(p.exitIp!)?.some(other => other.assignedTo)
  const assignable = (p: Proxy) => ready(p) && (allowSharedExit || unusedExit(p))
  const attention = accounts.filter(a => accountMeta.get(a.id)?.needsAttention)
  const failures = accounts.filter(a => a.syncError)
  const recentQuotas = accounts.filter(a => !a.syncError && a.syncedQuotaAt &&
    now - Date.parse(a.syncedQuotaAt) < 3600000)
  const recommended = recentQuotas.filter(a => !accountMeta.get(a.id)?.needsAttention &&
    a.review?.sessionState === 'signedIn' && (a.review.quotaUsed ?? 100) < 100 &&
    (!a.proxyId || proxyById.has(a.proxyId)))
    .sort((a, b) => a.review!.quotaUsed! - b.review!.quotaUsed!)[0]
  const freshIds = new Set(recentQuotas.map(a => a.id))
  const activeCount = accounts.filter(account => account.running || account.embedded).length
  const activeAccount = accounts.find(item => item.id === data?.activeEmbedded)
  return {
    accounts, sources, proxies, accountMeta, accountEffectiveIp, proxyById, allowSharedExit, canChooseProxy,
    exitGroups, exitCounts, healthy, failed, ready, assignable, unusedExit, duplicateCleanCount, failedProxyCount,
    activeCount, activeAccount, attention, failures, recentQuotas, recommended, freshIds, now,
  }
}

export type AccountModel = ReturnType<typeof accountModel>
