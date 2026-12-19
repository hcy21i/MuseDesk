import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const vite = await createServer({
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
})
after(() => vite.close())

const { applyDelta } = await vite.ssrLoadModule('/src/workspaceSync.ts')
const { accountModel } = await vite.ssrLoadModule('/src/accountModel.ts')
const { useAccountList } = await vite.ssrLoadModule('/src/useAccountList.ts')
const { AccountsPage } = await vite.ssrLoadModule('/src/AccountsPage.tsx')
const { useProxyFilters } = await vite.ssrLoadModule('/src/useProxyFilters.ts')
const { ProxiesPage } = await vite.ssrLoadModule('/src/ProxiesPage.tsx')
const { getExtraQuota, formatDate, localInput, reviewDue, remaining } = await vite.ssrLoadModule('/src/format.ts')
const { ErrorBoundary } = await vite.ssrLoadModule('/src/ErrorBoundary.tsx')

const now = Date.parse('2026-12-18T12:00:00Z')
const data = {
  clash: { sources: [] },
  accounts: [
    { id: 'a', name: 'Alpha', browser: 'edge', proxyId: 'p', syncedQuotaAt: '2026-12-18T11:59:00Z',
      review: { quotaUsed: 25, sessionState: 'signedIn' } },
    { id: 'b', name: 'Beta', browser: 'chrome', pinned: true, syncedQuotaAt: '2026-12-18T11:00:00Z',
      review: { quotaUsed: 1, sessionState: 'signedIn' } },
  ],
  proxies: [
    { id: 'p', name: 'Primary', scheme: 'http', exitIp: '192.0.2.1', assignedTo: 'Alpha' },
    { id: 'q', name: 'Duplicate', scheme: 'http', exitIp: '192.0.2.1' },
  ],
}

test('sorting does not change stored order and expired readings are excluded', () => {
  const model = accountModel(data, now)
  assert.deepEqual(model.accounts.map(a => a.id), ['b', 'a'])
  assert.deepEqual(data.accounts.map(a => a.id), ['a', 'b'])
  assert.deepEqual([...model.freshIds], ['a'])
  assert.equal(model.recommended.id, 'a')
})

test('shared exits are opt-in and a bound proxy remains selectable by its owner', () => {
  const model = accountModel(data, now)
  assert.equal(model.canChooseProxy(data.proxies[0], data.accounts[0]), true)
  assert.equal(model.assignable(data.proxies[1]), false)
  assert.equal(model.duplicateCleanCount, 1)
  assert.equal(accountModel({ ...data, allowSharedExit: true }, now).assignable(data.proxies[1]), true)
})

test('extra quota supports legacy text and structured values', () => {
  assert.equal(getExtraQuota({ extraTokens: '已使用 15%（剩余 10）' }).remaining, '剩余 10')
  assert.equal(getExtraQuota({ extraTokens: '15% used', extraUsed: 0 }).used, 0)
  assert.equal(getExtraQuota({}), null)
})

test('date helpers tolerate invalid strings without throwing', () => {
  assert.equal(formatDate('not-a-date'), '—')
  assert.equal(localInput('not-a-date'), '')
  assert.equal(reviewDue({ reviewAt: 'not-a-date' }, now), false)
  assert.equal(remaining('not-a-date', now), '—')
})

test('ErrorBoundary renders recovery fallback instead of blank page', () => {
  const boundary = new ErrorBoundary({ scope: 'page', children: null })
  boundary.state = ErrorBoundary.getDerivedStateFromError(new Error('boom'))
  const html = renderToStaticMarkup(boundary.render())
  assert.match(html, /当前页面渲染失败/)
  assert.match(html, /boom/)
  assert.match(html, /返回账号工作台/)
})

for (const accountView of ['grid', 'list']) {
  test('render accounts in ' + accountView + ' view with fresh and historical usage', () => {
    function Page() {
      const model = accountModel(data, now)
      const workspace = { accountView, busy: '' }
      const list = useAccountList('accounts', model, workspace)
      return createElement(AccountsPage, { model, list, workspace })
    }
    const html = renderToStaticMarkup(createElement(Page))
    assert.equal((html.match(/<article/g) ?? []).length, 2)
    assert.ok(html.indexOf('title="Beta"') < html.indexOf('title="Alpha"'))
    assert.match(html, /历史记录/)
    assert.equal(html.includes('class="account-row"'), accountView === 'list')
  })
}

test('proxy groups show the assigned node first and collapse duplicate exits', () => {
  function Page() {
    return createElement(ProxiesPage, {
      data, workspace: { busy: '' }, model: accountModel(data, now), filters: useProxyFilters(),
    })
  }
  const html = renderToStaticMarkup(createElement(Page))
  assert.match(html, /Primary/)
  assert.equal((html.match(/<article/g) ?? []).length, 1)
})

test('idle and delayed patches retain current object identity', () => {
  const base = { ...data, syncRevision: 5 }
  for (const syncRevision of [4, 5]) {
    assert.equal(applyDelta(base, { syncRevision, changes: { accounts: [] } }), base)
  }
})

test('runtime flags merge while persisted account replacements clear removed fields', () => {
  const base = { ...data, syncRevision: 1 }
  const next = applyDelta(base, {
    syncRevision: 3,
    changes: { activeEmbedded: 'a' },
    states: { a: { embedded: true, unread: true } },
    updatedAccounts: [{ id: 'b', name: 'Beta', browser: 'chrome' }],
  })
  assert.equal(next.activeEmbedded, 'a')
  assert.equal(next.accounts[0].review, data.accounts[0].review)
  assert.equal(next.accounts[0].unread, true)
  assert.equal(next.accounts[1].pinned, undefined)
  assert.equal(next.proxies, data.proxies)
  assert.equal(data.accounts[1].pinned, true)
})

test('replacement roster handles deletion, state-only changes preserve unrelated rows', () => {
  const next = applyDelta({ ...data, syncRevision: 2 }, {
    syncRevision: 3, changes: {}, states: { a: { suspended: true } },
  })
  assert.equal(next.accounts[1], data.accounts[1])
  const removed = applyDelta(next, { syncRevision: 4, changes: { accounts: [data.accounts[1]] } })
  assert.deepEqual(removed.accounts.map(a => a.id), ['b'])
})

test('automatic quota waits for visibility, never overlaps and uses the backend delay', async t => {
  const { startQuotaTimer } = await vite.ssrLoadModule('/src/useAutoQuota.ts')
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const page = new EventTarget()
  globalThis.document = page
  globalThis.window = globalThis
  let complete
  let calls = 0
  const stop = startQuotaTimer(() => {
    calls++
    return new Promise(resolve => { complete = resolve })
  }, { current: false })
  t.after(() => {
    stop()
    delete globalThis.window
    delete globalThis.document
  })
  t.mock.timers.tick(29000)
  page.hidden = true
  page.dispatchEvent(new Event('visibilitychange'))
  t.mock.timers.tick(60000)
  assert.equal(calls, 0)
  page.hidden = false
  page.dispatchEvent(new Event('visibilitychange'))
  t.mock.timers.tick(30000)
  t.mock.timers.tick(60000)
  assert.equal(calls, 1)
  complete(900)
  await Promise.resolve()
  t.mock.timers.tick(899999)
  assert.equal(calls, 1)
  t.mock.timers.tick(1)
  assert.equal(calls, 2)
  stop()
  complete(30)
  await Promise.resolve()
  t.mock.timers.tick(60000)
  assert.equal(calls, 2)
})
