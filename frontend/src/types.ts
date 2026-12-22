export type EventItem = { id: string; accountId: string; at: string; message: string; error: boolean; read: boolean }
export type Project = { id: string; name: string; notes: string; accounts: string[]; skills: string[]; files: string[] }
export type Mode = 'eco' | 'balanced' | 'performance'

export type Kind = 'chrome' | 'edge'
export type ThemePref = 'system' | 'light' | 'dark'
export type AccountView = 'grid' | 'list'
export type AccountFilter = 'all' | 'active' | 'stopped' | 'attention'
export type AccountSort = 'default' | 'active' | 'quota'
export type SkillSummary = {
  id: string; name: string; description: string; tags: string[]; kind: 'file' | 'bundle';
  entryFile: string; path: string; dirPath: string; fileCount: number; sizeBytes: number;
  updatedAt: string; preview: string; githubSource?: { repo: string; url: string; path: string }
}
export type SkillDetail = SkillSummary & { body: string; raw: string; files: string[] }
export type SkillSource = { name: string; template?: string; values?: Record<string, string> } & ({ skillId: string } | { url: string })
export type Review = {
  sessionState: 'unknown' | 'signedIn' | 'needsLogin'
  quotaUsed: number | null
  quotaReset: string | null
  reviewAt: string | null
  updatedAt: string
  planName?: string
  extraTokens?: string
  extraUsed?: number | null
  extraRemaining?: string
  extraNeverExpires?: boolean
}
export type ExtraQuotaInfo = {
  used: number | null
  remaining: string | null
  raw: string | null
  neverExpires: boolean
}
export type Account = {
  quotaHistory?: { day: string; at: string; used: number }[]
  id: string; name: string; note: string; browser: Kind; proxyId: string | null; running: boolean;
  floating?: boolean; combined?: boolean; review?: Review; embedded?: boolean; suspended?: boolean; language?: string; launchExitIp?: string
  checkedQuotaAt?: string; syncedQuotaAt?: string; syncError?: string
  group?: string; pinned?: boolean; avatar?: string; unread?: boolean
}
export type Proxy = {
  id: string; name: string; scheme: string; host?: string; port?: number; authenticated: boolean;
  assignedTo: string | null; assignedCount?: number; exitIp: string | null; checkedAt: string | null;
  dnsMode?: 'local' | 'remote' | 'auto'; localDns?: boolean; museCheck?: { ok: boolean; at: string; error?: string | null }; unavailable?: boolean; exitError?: string;
  source?: string; sourceLabel?: string; latencyMs?: number
}
export type ClashSource = { path: string; label: string; filter: string; exclude: string; count: number }
export type Browser = { kind: Kind; path: string; available: boolean; custom: string }
export type ReleaseInfo = { newer: boolean; version: string; notes: string; digest: string }
export type Snapshot = {
  syncRevision: number
  notifications: EventItem[]
  hasPassword: boolean; guided: boolean; projects: Project[]; dataPath: string; interrupted: boolean
  version: string
  favorites?: SkillSource[]
  bookmarks?: { id: string; title: string; url: string; accountId: string }[]
  files?: { id: string; name: string; path: string }[]
  launcherAvailable?: boolean; compact?: boolean
  accounts: Account[]; proxies: Proxy[]; browsers: Browser[]; notice?: string;
  skills?: SkillSummary[];
  activeEmbedded: string | null; allowSharedExit?: boolean;
  ui?: { windowSize?: 'compact' | 'standard' | 'wide'; theme: ThemePref; railCollapsed: boolean; accountView?: AccountView; performanceMode?: Mode; singleAccountMode?: boolean; autoQuota?: boolean; autoUpdate?: boolean };
  clash: { source: string; core: string; filter: string; exclude: string; sources?: ClashSource[] }
}
export type Tab = 'windows' | 'quota' | 'inbox' | 'accounts' | 'skills' | 'proxies' | 'settings'
export type Editor = { type: 'account'; account?: Account } | { type: 'proxy'; proxy?: Proxy } |
  { type: 'review'; account: Account } |
  { type: 'skill'; skill?: SkillDetail } |
  { type: 'removeSkill'; id: string; name: string } |
  { type: 'restore' } |
  { type: 'resetProfile'; account: Account } |
  { type: 'context'; text: string } |
  { type: 'clean'; mode: 'failed' | 'unbound' | 'duplicate'; count: number } |
  { type: 'removeSource'; source: string; label: string; count: number } |
  { type: 'remove'; entity: 'Account' | 'Proxy'; id: string; name: string }
